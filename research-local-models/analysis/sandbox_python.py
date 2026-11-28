"""Processo-filho que executa blocos Python de um plano, isolado e sem efeitos externos.

Lê do stdin um JSON {"blocos": [str, ...], "timeout_bloco": int} e escreve no stdout um JSON
com um resultado por bloco. Os blocos rodam em sequência num mesmo namespace (um bloco pode
usar funções definidas antes), cada um com limite de tempo.

Camadas de isolamento (Linux):
- executado com `python -I`, em diretório temporário vazio e ambiente mínimo (pelo chamador);
- limites de recursos: CPU, memória, tamanho de arquivo (0) e número de arquivos abertos;
- gancho de auditoria (PEP 578) que bloqueia escrita em arquivos, processos, rede, ctypes,
  remoção/renomeação de arquivos e bancos SQLite em disco;
- stdin vazio: `input()` termina com EOFError e o bloco é marcado como `requer_entrada`.
"""

import ast
import contextlib
import io
import json
import os
import re
import resource
import signal
import sys
import types

BLOQUEADOS_PREFIXO = ("os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty", "os.kill",
                      "os.remove", "os.unlink", "os.rename", "os.replace", "os.rmdir", "os.mkdir", "os.makedirs",
                      "os.chmod", "os.chown", "os.truncate", "os.symlink", "os.link", "os.putenv", "os.unsetenv",
                      "shutil.", "subprocess.", "socket.", "ctypes.", "urllib.", "http.client.", "webbrowser.",
                      "ftplib.", "smtplib.", "telnetlib.", "pty.", "winreg.", "msvcrt.")
MARCADOR_DE_LUGAR = re.compile(r"\.\.\.|…|<[A-Za-zÀ-ú_][^<>\n]{0,40}>")
ESCRITA = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


class Bloqueado(Exception):
    pass


class TempoEsgotado(BaseException):
    pass


def gancho(evento, argumentos):
    if evento.startswith(BLOQUEADOS_PREFIXO):
        raise Bloqueado(evento)
    if evento == "open":
        _, modo, flags = (list(argumentos) + [None, None, 0])[:3]
        if (isinstance(modo, str) and any(c in modo for c in "wax+")) or (isinstance(flags, int) and flags & ESCRITA):
            raise Bloqueado("open para escrita")
    if evento == "sqlite3.connect" and argumentos and str(argumentos[0]) != ":memory:":
        raise Bloqueado("sqlite3 em disco")


def alarme(*_):
    raise TempoEsgotado()


def main():
    entrada = json.loads(sys.stdin.read())
    blocos, limite = entrada["blocos"], int(entrada.get("timeout_bloco", 5))
    resource.setrlimit(resource.RLIMIT_CPU, (limite * len(blocos) + 5,) * 2)
    resource.setrlimit(resource.RLIMIT_AS, (1024 ** 3,) * 2)
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    signal.signal(signal.SIGALRM, alarme)
    sys.stdin = io.StringIO("")
    saida_real = sys.__stdout__
    resultados = []
    modulo = types.ModuleType("__main__")  # módulo real: unittest.main() encontra as classes de teste
    sys.modules["__main__"] = modulo
    namespace = modulo.__dict__
    sys.addaudithook(gancho)
    for codigo in blocos:
        try:
            arvore = ast.parse(codigo)
        except (SyntaxError, ValueError) as erro:
            # molde didático ("def f(a, b, ...)", "<condição>"): não verificável, não é erro
            status = "esquema_sintatico" if MARCADOR_DE_LUGAR.search(codigo) else "erro_sintaxe"
            resultados.append({"status": status, "erro": f"{type(erro).__name__}: {erro}"[:300]})
            continue
        capturado = io.StringIO()
        resultado = {"status": "ok"}
        signal.alarm(limite)
        try:
            with contextlib.redirect_stdout(capturado), contextlib.redirect_stderr(capturado):
                exec(compile(arvore, "<plano>", "exec"), namespace)
        except TempoEsgotado:
            resultado = {"status": "tempo_esgotado"}
        except Bloqueado as erro:
            resultado = {"status": "bloqueado", "erro": str(erro)}
        except EOFError:
            resultado = {"status": "requer_entrada"}
        except ModuleNotFoundError as erro:
            resultado = {"status": "dependencia_ausente", "erro": str(erro)[:200]}
        except SystemExit as erro:
            if erro.code not in (None, 0):
                resultado = {"status": "saida_nao_zero", "erro": f"SystemExit({erro.code})"}
        except MemoryError:
            resultado = {"status": "erro_execucao", "erro": "MemoryError"}
        except BaseException as erro:  # noqa: BLE001 - qualquer exceção do código gerado é um resultado
            if isinstance(erro, RuntimeError) and "Bloqueado" in type(erro.__context__).__name__:
                resultado = {"status": "bloqueado", "erro": str(erro.__context__)}
            else:
                resultado = {"status": "erro_execucao", "erro": f"{type(erro).__name__}: {erro}"[:300]}
        finally:
            signal.alarm(0)
        resultado["saida"] = capturado.getvalue()[:500]
        resultados.append(resultado)
    saida_real.write(json.dumps(resultados, ensure_ascii=False))
    saida_real.flush()


if __name__ == "__main__":
    main()
