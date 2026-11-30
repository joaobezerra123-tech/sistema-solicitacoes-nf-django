from .services import menu_por_perfil, perfil_de


def menu(request):
    """Disponibiliza o menu do perfil (RN06) e a tela atual para o base.html."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    tipo = perfil_de(user)
    atual = getattr(getattr(request, "resolver_match", None), "url_name", "")
    if atual in ("conferencia", "confirmacao"):
        atual = "nova"
    elif atual in ("iniciar_analise", "analisar"):
        atual = "fila"
    return {
        "menu_itens": [(rotulo, nome, nome == atual) for rotulo, nome in menu_por_perfil(tipo)],
        "perfil_nome": getattr(user.perfil, "get_tipo_display", lambda: "")() if hasattr(user, "perfil") else "",
    }
