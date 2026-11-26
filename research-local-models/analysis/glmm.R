# Modelos M1 e M2 do adendo-analise-v1 (lme4::glmer), com a hierarquia de
# simplificação S0 -> S1 -> S2 pré-registrada. O nível S3 (GEE) é executado em
# Python quando S0-S2 não convergem.
#
# Uso: Rscript analysis/glmm.R <especificacoes.json> <saida.json>
# Cada especificação: {"id", "modelo": "M1"|"M2", "dados": "<csv>"}.

suppressPackageStartupMessages({
  library(lme4)
  library(jsonlite)
})

args <- commandArgs(trailingOnly = TRUE)
especificacoes <- fromJSON(args[1], simplifyVector = FALSE)
saida <- args[2]

fixos <- list(
  M1 = "y ~ condicao + modelo + criterio",
  M2 = "y ~ condicao * lp + criterio"
)
aleatorios <- list(
  S0 = "(1 | topico) + (1 | par) + (1 | plano)",
  S1 = "(1 | topico) + (1 | plano)",
  S2 = "(1 | topico)"
)

ajustar <- function(formula, dados) {
  avisos <- character(0)
  ajuste <- withCallingHandlers(
    tryCatch(
      glmer(as.formula(formula), data = dados, family = binomial(link = "logit"), nAGQ = 1,
            control = glmerControl(optimizer = "bobyqa", optCtrl = list(maxfun = 2e5))),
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
       variancias_aleatorias = lapply(seq_len(nrow(variancias)), function(i) list(grupo = variancias$grp[i], variancia = variancias$vcov[i])),
       singular = isSingular(ajuste), n_observacoes = nobs(ajuste), aic = AIC(ajuste))
}

resultados <- lapply(especificacoes, function(especificacao) {
  dados <- read.csv(especificacao$dados, stringsAsFactors = FALSE, encoding = "UTF-8")
  dados$condicao <- relevel(factor(dados$condicao), ref = "C1")
  dados$criterio <- factor(dados$criterio)
  if ("modelo" %in% names(dados)) dados$modelo <- relevel(factor(dados$modelo), ref = "llama3.2:1b")
  tentativas <- list()
  for (nivel in names(aleatorios)) {
    formula <- paste(fixos[[especificacao$modelo]], "+", aleatorios[[nivel]])
    r <- ajustar(formula, dados)
    tentativas[[nivel]] <- list(formula = formula, convergiu = r$convergiu, avisos = r$avisos,
                                erro = if (inherits(r$ajuste, "falha")) r$ajuste$mensagem else NULL)
    if (r$convergiu) {
      return(list(id = especificacao$id, modelo = especificacao$modelo, nivel = nivel, convergiu = TRUE,
                  tentativas = tentativas, resultado = resumir(r$ajuste)))
    }
  }
  list(id = especificacao$id, modelo = especificacao$modelo, nivel = NULL, convergiu = FALSE, tentativas = tentativas)
})

write_json(list(r_versao = R.version.string, lme4_versao = as.character(packageVersion("lme4")), resultados = resultados),
           saida, auto_unbox = TRUE, digits = NA, pretty = TRUE, null = "null")
