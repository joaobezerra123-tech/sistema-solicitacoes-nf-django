import base64
from datetime import date
from decimal import Decimal
from functools import wraps

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import services
from .forms import AnaliseForm, CorrecaoForm, FiltroForm, LoginForm, RedefinirSenhaForm, SolicitacaoForm
from .models import Anexo, EmpresaParque, Fornecedor, Perfil, Regional, Solicitacao
from .services import RegraViolada, perfil_de

SESSAO_RASCUNHO = "rascunho_solicitacao"


def perfil_requerido(*tipos):
    """RN06: só os perfis indicados acessam a tela; os demais voltam ao início."""
    def deco(view):
        @wraps(view)
        @login_required
        def inner(request, *args, **kwargs):
            if perfil_de(request.user) not in tipos:
                messages.warning(request, "Seu perfil não tem acesso a essa função.")
                return redirect("inicio")
            return view(request, *args, **kwargs)
        return inner
    return deco


# ---------------------------------------------------------------------------
# UC01 – Autenticar-se
# ---------------------------------------------------------------------------
def login_view(request):
    if request.user.is_authenticated:
        return redirect("inicio")
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user, msg = services.autenticar(form.cleaned_data["email"], form.cleaned_data["senha"])
        if user:
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            return redirect("inicio")
        form.add_error(None, msg)
    return render(request, "solicitacoes/login.html", {"form": form, "usuarios_demo": USUARIOS_DEMO})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("login")


def redefinir_senha(request):
    form = RedefinirSenhaForm(request.POST or None)
    enviado = request.method == "POST" and form.is_valid()
    # Mesma mensagem exista ou não o e-mail (segurança)
    return render(request, "solicitacoes/redefinir.html", {"form": form, "enviado": enviado})


USUARIOS_DEMO = [
    ("Solicitante", "solicitante@empresa.com", "Solic@2026"),
    ("Solicitante (outro)", "carlos@empresa.com", "Carlos@2026"),
    ("Responsável pelo lançamento", "responsavel@empresa.com", "Resp@2026"),
    ("Gestor", "gestor@empresa.com", "Gest@2026"),
]


# ---------------------------------------------------------------------------
# Início
# ---------------------------------------------------------------------------
@login_required
def inicio(request):
    tipo = perfil_de(request.user)
    sols = list(services.visiveis(request.user))
    if tipo == Perfil.RESPONSAVEL:
        fila = services.fila_de_analise()
        metricas = [("Na fila de análise", len(fila)),
                    ("Aguardando análise", sum(s.status == Solicitacao.AGUARDANDO for s in fila)),
                    ("Em análise", sum(s.status == Solicitacao.EM_ANALISE for s in fila)),
                    ("Em atraso", sum(s.esta_em_atraso() for s in fila))]
    else:
        metricas = [("Solicitações visíveis", len(sols)),
                    ("Pendentes", sum(s.status == Solicitacao.PENDENTE for s in sols)),
                    ("Concluídas", sum(s.status == Solicitacao.CONCLUIDA for s in sols)),
                    ("Em atraso", sum(s.esta_em_atraso() for s in sols))]
    pendentes = [s for s in sols if s.status == Solicitacao.PENDENTE] if tipo == Perfil.SOLICITANTE else []
    return render(request, "solicitacoes/inicio.html",
                  {"metricas": metricas, "pendentes": pendentes, "recentes": sols[:5]})


# ---------------------------------------------------------------------------
# UC03 / UC04 – Cadastrar solicitação (formulário → conferência → confirmação)
# ---------------------------------------------------------------------------
def _rascunho_para_sessao(dados, anexos_novos, anexos_antigos):
    anexos = list(anexos_antigos)
    nomes = {a["nome"] for a in anexos}
    for f in anexos_novos:
        if f.name not in nomes:
            anexos.append({"nome": f.name, "tipo": f.content_type or "",
                           "b64": base64.b64encode(f.read()).decode("ascii")})
    return {
        "fornecedor": dados["fornecedor"].pk, "regional": dados["regional"].pk, "empresa": dados["empresa"].pk,
        "contrato": dados["contrato"], "escopo": dados["escopo"], "orcamento": dados["orcamento"],
        "numero_nota": dados["numero_nota"], "valor_total": str(dados["valor_total"]),
        "data_recebimento": dados["data_recebimento"].isoformat(), "observacoes": dados.get("observacoes", ""),
        "anexos": anexos,
    }


def _rascunho_para_dados(r):
    return {
        "fornecedor": Fornecedor.objects.get(pk=r["fornecedor"]),
        "regional": Regional.objects.get(pk=r["regional"]),
        "empresa": EmpresaParque.objects.select_related("regional").get(pk=r["empresa"]),
        "contrato": r["contrato"], "escopo": r["escopo"], "orcamento": r["orcamento"],
        "numero_nota": r["numero_nota"], "valor_total": Decimal(r["valor_total"]),
        "data_recebimento": date.fromisoformat(r["data_recebimento"]), "observacoes": r["observacoes"],
    }


@perfil_requerido(Perfil.SOLICITANTE)
def nova(request):
    rascunho = request.session.get(SESSAO_RASCUNHO)
    antigos = rascunho["anexos"] if rascunho else []
    if request.method == "POST":
        if "remover_anexos" in request.POST:
            if rascunho:
                rascunho["anexos"] = []
                request.session[SESSAO_RASCUNHO] = rascunho
            return redirect(f"{_url('nova')}?editar=1")
        form = SolicitacaoForm(request.POST, request.FILES, anexos_guardados=len(antigos))
        if form.is_valid():
            request.session[SESSAO_RASCUNHO] = _rascunho_para_sessao(form.cleaned_data, form.cleaned_data["anexos"],
                                                                     antigos)
            return redirect("conferencia")
    else:
        inicial = {}
        if rascunho and request.GET.get("editar"):
            inicial = {k: v for k, v in rascunho.items() if k != "anexos"}
        else:
            request.session.pop(SESSAO_RASCUNHO, None)
            antigos = []
        form = SolicitacaoForm(initial=inicial, anexos_guardados=len(antigos))
    empresas = EmpresaParque.objects.select_related("regional")
    return render(request, "solicitacoes/nova.html",
                  {"form": form, "anexos_guardados": antigos, "empresas": empresas})


@perfil_requerido(Perfil.SOLICITANTE)
def conferencia(request):
    r = request.session.get(SESSAO_RASCUNHO)
    if not r:
        return redirect("nova")
    dados = _rascunho_para_dados(r)
    if request.method == "POST":
        dup = services.buscar_duplicada(dados["fornecedor"], dados["numero_nota"])
        if dup:                                     # outra pessoa pode ter cadastrado nesse meio tempo
            messages.error(request, f"Já existe a solicitação {dup.protocolo} para esta nota (RN03).")
            return redirect(f"{_url('nova')}?editar=1")
        anexos = [(a["nome"], a["tipo"], base64.b64decode(a["b64"])) for a in r["anexos"]]
        try:
            s = services.criar_solicitacao(dados, anexos, request.user)
        except RegraViolada as e:
            messages.error(request, str(e))
            return redirect(f"{_url('nova')}?editar=1")
        request.session.pop(SESSAO_RASCUNHO, None)
        return redirect("confirmacao", pk=s.pk)
    return render(request, "solicitacoes/conferencia.html",
                  {"d": dados, "anexos": [a["nome"] for a in r["anexos"]]})


@perfil_requerido(Perfil.SOLICITANTE)
def confirmacao(request, pk):
    s = get_object_or_404(Solicitacao, pk=pk, solicitante=request.user)
    return render(request, "solicitacoes/confirmacao.html", {"s": s})


def _url(nome):
    from django.urls import reverse
    return reverse(nome)


# ---------------------------------------------------------------------------
# UC05–UC07 – Consultar, filtrar, detalhes; UC08 – Corrigir pendência
# ---------------------------------------------------------------------------
@login_required
def consulta(request):
    filtro = FiltroForm(request.GET or None)
    qs = services.visiveis(request.user)
    if filtro.is_valid():
        f = filtro.cleaned_data
        qs = services.filtrar(qs, f["fornecedor"].pk if f["fornecedor"] else "", f["status"], f["busca"])
    lista = list(qs)
    selecionada = _selecionada(request, lista)
    pode_corrigir = (selecionada is not None and selecionada.status == Solicitacao.PENDENTE
                     and selecionada.solicitante_id == request.user.pk
                     and perfil_de(request.user) == Perfil.SOLICITANTE)
    contexto = {
        "filtro": filtro, "lista": lista, "s": selecionada,
        "metricas": [("Encontradas", len(lista)),
                     ("Pendentes", sum(x.status == Solicitacao.PENDENTE for x in lista)),
                     ("Concluídas", sum(x.status == Solicitacao.CONCLUIDA for x in lista)),
                     ("Em atraso (RN10)", sum(x.esta_em_atraso() for x in lista))],
        "correcao": CorrecaoForm() if pode_corrigir else None,
        "querystring": _sem_ver(request),
    }
    return render(request, "solicitacoes/consulta.html", contexto)


def _sem_ver(request):
    q = request.GET.copy()
    q.pop("ver", None)
    return q.urlencode()


def _selecionada(request, lista):
    ver = request.GET.get("ver")
    if ver and ver.isdigit():
        return next((x for x in lista if x.pk == int(ver)), None)
    return None


def _ler_arquivos(arquivos):
    return [(f.name, f.content_type or "", f.read()) for f in arquivos]


@require_POST
@perfil_requerido(Perfil.SOLICITANTE)
def corrigir(request, pk):
    s = get_object_or_404(Solicitacao, pk=pk)
    form = CorrecaoForm(request.POST, request.FILES)
    if not form.is_valid():
        for erros in form.errors.values():
            for e in erros:
                messages.error(request, e)
        return redirect(f"{_url('consulta')}?ver={s.pk}")
    try:
        services.reenviar_correcao(s, request.user, form.cleaned_data["comentario"],
                                   _ler_arquivos(form.cleaned_data["anexos"]))
        messages.success(request, f"{s.protocolo} reenviada para análise. O prazo do Responsável recomeça agora.")
    except RegraViolada as e:
        messages.error(request, str(e))
    return redirect(f"{_url('consulta')}?ver={s.pk}")


@login_required
def baixar_anexo(request, pk):
    a = get_object_or_404(Anexo.objects.select_related("solicitacao"), pk=pk)
    if not services.visiveis(request.user).filter(pk=a.solicitacao_id).exists():   # RN06
        raise Http404
    resp = HttpResponse(bytes(a.conteudo), content_type=a.tipo or "application/octet-stream")
    resp["Content-Disposition"] = f'attachment; filename="{a.nome_arquivo}"'
    return resp


# ---------------------------------------------------------------------------
# UC09 / UC10 – Fila de análise do Responsável pelo lançamento
# ---------------------------------------------------------------------------
@perfil_requerido(Perfil.RESPONSAVEL)
def fila(request):
    lista = services.fila_de_analise()
    selecionada = _selecionada(request, lista)
    pendentes = list(services.visiveis(request.user).filter(status=Solicitacao.PENDENTE))
    return render(request, "solicitacoes/fila.html", {
        "lista": lista, "s": selecionada, "pendentes": pendentes, "analise": AnaliseForm(),
        "metricas": [("Na fila", len(lista)),
                     ("Aguardando análise", sum(x.status == Solicitacao.AGUARDANDO for x in lista)),
                     ("Em análise", sum(x.status == Solicitacao.EM_ANALISE for x in lista)),
                     ("Em atraso", sum(x.esta_em_atraso() for x in lista))],
    })


@require_POST
@perfil_requerido(Perfil.RESPONSAVEL)
def iniciar_analise(request, pk):
    s = get_object_or_404(Solicitacao, pk=pk)
    try:
        services.atualizar_status(s, Solicitacao.EM_ANALISE, request.user)
        messages.success(request, f"Análise de {s.protocolo} iniciada.")
    except RegraViolada as e:
        messages.error(request, str(e))
    return redirect(f"{_url('fila')}?ver={s.pk}")


@require_POST
@perfil_requerido(Perfil.RESPONSAVEL)
def analisar(request, pk):
    s = get_object_or_404(Solicitacao, pk=pk)
    form = AnaliseForm(request.POST)
    if form.is_valid():
        novo = form.cleaned_data["decisao"]
        try:
            services.atualizar_status(s, novo, request.user, form.cleaned_data["comentario"])
            if novo == Solicitacao.PENDENTE:
                messages.success(request, f"Pendência registrada em {s.protocolo}. O solicitante verá o pedido.")
            else:
                messages.success(request, f"{s.protocolo} concluída.")
            return redirect("fila")
        except RegraViolada as e:
            messages.error(request, str(e))
    return redirect(f"{_url('fila')}?ver={s.pk}")


# ---------------------------------------------------------------------------
# UC11 – Painel gerencial (Release 3)
# ---------------------------------------------------------------------------
@perfil_requerido(Perfil.GESTOR)
def painel(request):
    return render(request, "solicitacoes/futura.html",
                  {"titulo": "Painel gerencial", "release": "Release 3", "estoria": "EU04"})
