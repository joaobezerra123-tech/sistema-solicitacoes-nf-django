"""Regras de negócio que mexem no banco (RN01–RN11). As views só chamam estas funções."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import regras
from .models import Anexo, ContratoSAP, HistoricoAndamento, Pendencia, Perfil, Solicitacao

MSG_INVALIDO = "E-mail ou senha inválidos."


class RegraViolada(Exception):
    """Uma regra de negócio impediu a operação; a mensagem é exibida ao usuário."""


def perfil_de(user):
    return getattr(getattr(user, "perfil", None), "tipo", None)


# ---------------------------------------------------------------------------
# UC01 – Autenticar-se (RN09)
# ---------------------------------------------------------------------------
def autenticar(email, senha, momento=None):
    """Retorna (usuario, "") ou (None, mensagem). O bloqueio fica no banco."""
    momento = momento or timezone.now()
    email = (email or "").strip().lower()
    user = get_user_model().objects.filter(username=email).select_related("perfil").first()
    if user is None or perfil_de(user) is None:
        return None, MSG_INVALIDO                      # mensagem genérica
    p = user.perfil
    if p.bloqueado_ate and momento < p.bloqueado_ate:
        minutos = int((p.bloqueado_ate - momento).total_seconds() // 60) + 1
        return None, f"Acesso bloqueado por excesso de tentativas. Tente novamente em {minutos} min."
    if not user.is_active:
        return None, "Acesso desativado. Procure o administrador do sistema."
    if not user.check_password(senha or ""):
        p.tentativas_falhas += 1
        if p.tentativas_falhas >= regras.MAX_TENTATIVAS:
            p.bloqueado_ate = momento + timedelta(minutes=regras.MINUTOS_BLOQUEIO)
            p.tentativas_falhas = 0
            p.save(update_fields=["tentativas_falhas", "bloqueado_ate"])
            return None, (f"Acesso bloqueado por {regras.MINUTOS_BLOQUEIO} minutos após "
                          f"{regras.MAX_TENTATIVAS} tentativas inválidas.")
        p.save(update_fields=["tentativas_falhas"])
        return None, MSG_INVALIDO
    p.tentativas_falhas = 0
    p.bloqueado_ate = None
    p.save(update_fields=["tentativas_falhas", "bloqueado_ate"])
    return user, ""


def menu_por_perfil(tipo):
    """RN06: (rótulo, nome da URL) visíveis para cada perfil."""
    if tipo == Perfil.SOLICITANTE:
        return [("Início", "inicio"), ("Nova solicitação", "nova"), ("Consultar solicitações", "consulta")]
    if tipo == Perfil.RESPONSAVEL:
        return [("Início", "inicio"), ("Fila de análise", "fila"), ("Consultar solicitações", "consulta")]
    if tipo == Perfil.GESTOR:
        return [("Início", "inicio"), ("Consultar solicitações", "consulta"), ("Painel gerencial", "painel")]
    return [("Início", "inicio")]


# ---------------------------------------------------------------------------
# Consultas (UC05, UC09)
# ---------------------------------------------------------------------------
def _base():
    return (Solicitacao.objects
            .select_related("fornecedor", "contrato", "empresa__regional", "solicitante", "responsavel")
            .prefetch_related("pendencias"))


def visiveis(user):
    """RN06: Solicitante vê apenas as próprias; demais perfis veem todas."""
    qs = _base()
    if perfil_de(user) == Perfil.SOLICITANTE:
        qs = qs.filter(solicitante=user)
    return qs


def filtrar(qs, fornecedor_id="", status="", busca=""):
    if fornecedor_id:
        qs = qs.filter(fornecedor_id=fornecedor_id)
    if status:
        qs = qs.filter(status=status)
    busca = (busca or "").strip().upper()
    if busca:
        if busca.startswith("SOL-") and busca[4:].isdigit():
            qs = qs.filter(pk=int(busca[4:]))
        else:
            qs = qs.filter(nota_normalizada__contains=regras.normalizar_nota(busca))
    return qs


def fila_de_analise():
    """UC09: com o Responsável, mais urgentes primeiro."""
    fila = list(_base().filter(status__in=Solicitacao.COM_RESPONSAVEL))
    return sorted(fila, key=lambda s: s.prazo_analise())


def buscar_duplicada(fornecedor, numero_nota):
    return Solicitacao.objects.filter(fornecedor=fornecedor,
                                      nota_normalizada=regras.normalizar_nota(numero_nota)).first()


# ---------------------------------------------------------------------------
# UC03 / UC04 – Cadastrar solicitação com anexos
# ---------------------------------------------------------------------------
def criar_solicitacao(dados, anexos, usuario, momento=None):
    """dados: campos já validados pelo formulário; anexos: lista de (nome, tipo, bytes)."""
    if perfil_de(usuario) != Perfil.SOLICITANTE:
        raise RegraViolada("Apenas o Solicitante cadastra solicitações (RN06).")
    if not anexos:
        raise RegraViolada("Anexe ao menos um documento (PDF, XML, JPG ou PNG).")
    momento = momento or timezone.now()
    try:
        with transaction.atomic():
            contrato, _ = ContratoSAP.objects.update_or_create(
                fornecedor=dados["fornecedor"], numero=dados["contrato"].strip(),
                defaults={"escopo": dados["escopo"].strip()})
            s = Solicitacao.objects.create(
                solicitante=usuario, fornecedor=dados["fornecedor"], contrato=contrato, empresa=dados["empresa"],
                orcamento=dados["orcamento"], numero_nota=dados["numero_nota"].strip(),
                valor_total=dados["valor_total"], data_recebimento=dados["data_recebimento"],
                observacoes=(dados.get("observacoes") or "").strip(),
                status=Solicitacao.AGUARDANDO, data_abertura=momento, entrada_fila=momento)
            for nome, tipo, conteudo in anexos:
                Anexo.objects.create(solicitacao=s, nome_arquivo=nome, tipo=tipo or "",
                                     tamanho_bytes=len(conteudo), conteudo=conteudo, data_envio=momento)
            HistoricoAndamento.objects.create(solicitacao=s, autor=usuario, data_hora=momento,
                                              status_novo=Solicitacao.AGUARDANDO,
                                              comentario="Solicitação registrada.")
    except IntegrityError:
        dup = buscar_duplicada(dados["fornecedor"], dados["numero_nota"])
        prot = f" ({dup.protocolo})" if dup else ""
        raise RegraViolada(f"Já existe uma solicitação para esta nota deste fornecedor{prot} (RN03).")
    return s


# ---------------------------------------------------------------------------
# UC10 – Atualizar status (Responsável) e UC08 – Corrigir pendência (Solicitante)
# ---------------------------------------------------------------------------
TRANSICOES_RESPONSAVEL = {                       # RN08
    Solicitacao.AGUARDANDO: (Solicitacao.EM_ANALISE,),
    Solicitacao.EM_ANALISE: (Solicitacao.PENDENTE, Solicitacao.CONCLUIDA),
}
TEXTO_PADRAO = {Solicitacao.EM_ANALISE: "Análise iniciada.", Solicitacao.CONCLUIDA: "Nota lançada no SAP."}


def atualizar_status(s, novo, usuario, comentario="", momento=None):
    if perfil_de(usuario) != Perfil.RESPONSAVEL:
        raise RegraViolada("Apenas o Responsável pelo lançamento pode alterar o status (RN07).")
    if novo not in TRANSICOES_RESPONSAVEL.get(s.status, ()):
        raise RegraViolada(f"Não é permitido passar de “{s.get_status_display()}” para "
                           f"“{dict(Solicitacao.STATUS).get(novo, novo)}” (RN08).")
    comentario = (comentario or "").strip()
    if novo == Solicitacao.PENDENTE and not comentario:
        raise RegraViolada("Descreva a pendência para o solicitante (RN11).")
    momento = momento or timezone.now()
    with transaction.atomic():
        anterior = s.status
        s.status = novo
        s.responsavel = usuario
        s.save(update_fields=["status", "responsavel"])
        if novo == Solicitacao.PENDENTE:
            Pendencia.objects.create(solicitacao=s, descricao=comentario, data_abertura=momento)
        HistoricoAndamento.objects.create(solicitacao=s, autor=usuario, data_hora=momento,
                                          status_anterior=anterior, status_novo=novo,
                                          comentario=comentario or TEXTO_PADRAO.get(novo, ""))


def reenviar_correcao(s, usuario, comentario, anexos, momento=None):
    if perfil_de(usuario) != Perfil.SOLICITANTE or s.solicitante_id != usuario.pk:
        raise RegraViolada("Apenas o solicitante que abriu a solicitação pode corrigi-la (RN06).")
    if s.status != Solicitacao.PENDENTE:
        raise RegraViolada("Só é possível corrigir solicitações com status “Pendente”.")
    comentario = (comentario or "").strip()
    if not comentario:
        raise RegraViolada("Descreva o que foi corrigido.")
    for nome, _tipo, conteudo in anexos:
        erro = regras.erro_anexo(nome, len(conteudo))
        if erro:
            raise RegraViolada(erro)
    momento = momento or timezone.now()
    with transaction.atomic():
        s.pendencias.filter(data_resolucao__isnull=True).update(data_resolucao=momento)
        for nome, tipo, conteudo in anexos:
            Anexo.objects.create(solicitacao=s, nome_arquivo=nome, tipo=tipo or "",
                                 tamanho_bytes=len(conteudo), conteudo=conteudo, data_envio=momento)
        s.status = Solicitacao.EM_ANALISE
        s.entrada_fila = momento                   # o prazo recomeça (RN10)
        s.save(update_fields=["status", "entrada_fila"])
        HistoricoAndamento.objects.create(solicitacao=s, autor=usuario, data_hora=momento,
                                          status_anterior=Solicitacao.PENDENTE, status_novo=Solicitacao.EM_ANALISE,
                                          comentario=f"Correção enviada: {comentario}")
