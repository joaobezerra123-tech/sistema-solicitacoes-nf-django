"""Regras puras (sem banco): constantes e cálculos usados pelos models e serviços.

Os identificadores RNxx seguem o Documento de Requisitos.
"""
from datetime import timedelta

PRAZO_ANALISE_DIAS_UTEIS = 2            # RN10
MAX_TENTATIVAS = 5                      # RN09
MINUTOS_BLOQUEIO = 15                   # RN09
FORMATOS_ANEXO = {"pdf", "xml", "jpg", "jpeg", "png"}   # RN02
TAMANHO_MAX_ANEXO = 10 * 1024 * 1024    # RN02 (10 MB)


def normalizar_nota(numero):
    """'NF-1024' e 'nf 1024' viram 'NF1024' (usado na unicidade da RN03)."""
    return "".join(ch for ch in (numero or "").upper() if ch.isalnum())


def extensao(nome):
    return nome.rsplit(".", 1)[-1].lower() if "." in (nome or "") else ""


def erro_anexo(nome, tamanho):
    """RN02: devolve a mensagem de erro de um arquivo, ou None se estiver ok."""
    if extensao(nome) not in FORMATOS_ANEXO:
        return f"Formato não permitido: {nome}. Use PDF, XML, JPG ou PNG."
    if tamanho > TAMANHO_MAX_ANEXO:
        return f"O arquivo {nome} passa de 10 MB."
    return None


def somar_dias_uteis(inicio, dias):
    """Soma dias úteis (seg–sex) mantendo o horário. Feriados não são considerados.

    Funciona com datetime com ou sem fuso; o dia da semana é o do próprio valor
    (os serviços passam sempre o horário local de Brasília).
    """
    d, contados = inicio, 0
    while contados < dias:
        d += timedelta(days=1)
        if d.weekday() < 5:
            contados += 1
    return d
