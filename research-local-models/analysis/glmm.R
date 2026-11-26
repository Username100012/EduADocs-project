# Modelos M1 e M2 (lme4::glmer) conforme adendo-analise-v1 e, nos pontos A1 e A4,
# adendo-analise-v2. Hierarquias de simplificação:
#   M1: S0 -> S1 -> S2 (v1)
#   M2: S0 -> S1' -> S1 -> S2, mantendo (1 | modelo) (v2, A1)
# O nível S3 (GEE) é executado em Python quando nenhum nível converge.
# Efeitos marginais (v2, A4): marginaleffects::avg_comparisons, efeitos fixos apenas.
#
# Uso: Rscript analysis/glmm.R <especificacoes.json> <saida.json>
# Cada especificação: {"id", "modelo": "M1"|"M2", "dados": "<csv>",
#   "maxfun_por_nivel": {"S0": 10}  # opcional; SOMENTE para testes de não convergência}

lib <- Sys.getenv("R_LIBS_USER")
if (nzchar(lib) && dir.exists(lib)) .libPaths(c(lib, .libPaths()))
suppressPackageStartupMessages({
  library(lme4)
  library(jsonlite)
})
tem_me <- requireNamespace("marginaleffects", quietly = TRUE)

args <- commandArgs(trailingOnly = TRUE)
especificacoes <- fromJSON(args[1], simplifyVector = FALSE)
saida <- args[2]

fixos <- list(
  M1 = "y ~ condicao + modelo + criterio",
  M2 = "y ~ condicao * lp + criterio"
)
niveis <- list(
  M1 = list(S0 = "(1 | topico) + (1 | par) + (1 | plano)",
            S1 = "(1 | topico) + (1 | plano)",
            S2 = "(1 | topico)"),
  M2 = list(S0 = "(1 + condicao | modelo) + (1 | topico) + (1 | par) + (1 | plano)",
            "S1'" = "(1 | modelo) + (1 | topico) + (1 | par) + (1 | plano)",
            S1 = "(1 | modelo) + (1 | topico) + (1 | plano)",
            S2 = "(1 | modelo) + (1 | topico)")
)

ajustar <- function(formula, dados, maxfun) {
  avisos <- character(0)
  ajuste <- withCallingHandlers(
    tryCatch(
      glmer(as.formula(formula), data = dados, family = binomial(link = "logit"), nAGQ = 1,
            control = glmerControl(optimizer = "bobyqa", optCtrl = list(maxfun = maxfun))),
      error = function(e) structure(list(mensagem = conditionMessage(e)), class = "falha")
    ),
    warning = function(w) {
      avisos <<- c(avisos, conditionMessage(w))
      invokeRestart("muffleWarning")
    }
  )
  mensagens_lme4 <- if (!inherits(ajuste, "falha")) ajuste@optinfo$conv$lme4$messages else NULL
  convergiu <- !inherits(ajuste, "falha") &&
    !any(grepl("converge", c(avisos, mensagens_lme4), ignore.case = TRUE))
  list(ajuste = ajuste, convergiu = convergiu, avisos = unique(c(avisos, mensagens_lme4)))
}

resumir <- function(ajuste) {
  coeficientes <- summary(ajuste)$coefficients
  linhas <- lapply(rownames(coeficientes), function(nome) {
    est <- coeficientes[nome, "Estimate"]; ep <- coeficientes[nome, "Std. Error"]
    list(termo = nome, estimativa = est, erro_padrao = ep,
         z = coeficientes[nome, "z value"], p = coeficientes[nome, "Pr(>|z|)"],
         odds_ratio = exp(est), ic95_inferior = exp(est - 1.959964 * ep), ic95_superior = exp(est + 1.959964 * ep))
  })
  variancias <- as.data.frame(VarCorr(ajuste))
  list(coeficientes = linhas,
       variancias_aleatorias = lapply(seq_len(nrow(variancias)), function(i)
         list(grupo = variancias$grp[i], termo1 = variancias$var1[i], termo2 = variancias$var2[i], variancia = variancias$vcov[i])),
       singular = isSingular(ajuste), n_observacoes = nobs(ajuste), aic = AIC(ajuste))
}

linhas_me <- function(objeto, por) {
  d <- as.data.frame(objeto)
  lapply(seq_len(nrow(d)), function(i) {
    linha <- list(contraste = as.character(d$contrast[i]), estimativa_pp = 100 * d$estimate[i],
                  erro_padrao_pp = 100 * d$std.error[i], ic95_inferior_pp = 100 * d$conf.low[i],
                  ic95_superior_pp = 100 * d$conf.high[i], p = d$p.value[i])
    if (!is.null(por)) linha[[por]] <- if (is.numeric(d[[por]])) d[[por]][i] else as.character(d[[por]][i])
    linha
  })
}

efeitos_marginais <- function(ajuste, modelo) {
  if (!tem_me) return(list(status = "nao_calculado: pacote marginaleffects ausente"))
  tryCatch({
    resultado <- list(status = "ok", pacote = "marginaleffects",
                      versao = as.character(packageVersion("marginaleffects")),
                      metodo = "avg_comparisons, delta method, re.form = NA")
    resultado$global <- linhas_me(marginaleffects::avg_comparisons(ajuste, variables = "condicao", re.form = NA), NULL)
    por <- if (modelo == "M1") "modelo" else "lp"
    resultado[[paste0("por_", por)]] <- linhas_me(
      marginaleffects::avg_comparisons(ajuste, variables = "condicao", by = por, re.form = NA), por)
    resultado
  }, error = function(e) list(status = paste("erro:", conditionMessage(e))))
}

resultados <- lapply(especificacoes, function(especificacao) {
  dados <- read.csv(especificacao$dados, stringsAsFactors = FALSE, encoding = "UTF-8")
  dados$condicao <- relevel(factor(dados$condicao), ref = "C1")
  dados$criterio <- factor(dados$criterio)
  dados$modelo <- factor(dados$modelo)
  if (especificacao$modelo == "M1" && "llama3.2:1b" %in% levels(dados$modelo)) dados$modelo <- relevel(dados$modelo, ref = "llama3.2:1b")
  limites <- especificacao$maxfun_por_nivel
  tentativas <- list()
  for (nivel in names(niveis[[especificacao$modelo]])) {
    formula <- paste(fixos[[especificacao$modelo]], "+", niveis[[especificacao$modelo]][[nivel]])
    maxfun <- if (!is.null(limites[[nivel]])) limites[[nivel]] else 2e5
    r <- ajustar(formula, dados, maxfun)
    tentativas[[nivel]] <- list(formula = formula, maxfun = maxfun, convergiu = r$convergiu, avisos = r$avisos,
                                erro = if (inherits(r$ajuste, "falha")) r$ajuste$mensagem else NULL)
    if (r$convergiu) {
      return(list(id = especificacao$id, modelo = especificacao$modelo, nivel = nivel, convergiu = TRUE,
                  tentativas = tentativas, resultado = resumir(r$ajuste),
                  efeitos_marginais = efeitos_marginais(r$ajuste, especificacao$modelo)))
    }
  }
  list(id = especificacao$id, modelo = especificacao$modelo, nivel = NULL, convergiu = FALSE, tentativas = tentativas)
})

write_json(list(r_versao = R.version.string, lme4_versao = as.character(packageVersion("lme4")),
                marginaleffects_versao = if (tem_me) as.character(packageVersion("marginaleffects")) else NULL,
                resultados = resultados),
           saida, auto_unbox = TRUE, digits = NA, pretty = TRUE, null = "null")
