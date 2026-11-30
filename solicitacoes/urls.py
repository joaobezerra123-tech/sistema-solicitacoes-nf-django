from django.urls import path

from . import views

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("entrar/", views.login_view, name="login"),
    path("sair/", views.logout_view, name="logout"),
    path("redefinir-senha/", views.redefinir_senha, name="redefinir_senha"),
    path("nova/", views.nova, name="nova"),
    path("nova/conferencia/", views.conferencia, name="conferencia"),
    path("solicitacoes/<int:pk>/registrada/", views.confirmacao, name="confirmacao"),
    path("solicitacoes/", views.consulta, name="consulta"),
    path("solicitacoes/<int:pk>/corrigir/", views.corrigir, name="corrigir"),
    path("anexos/<int:pk>/", views.baixar_anexo, name="anexo"),
    path("fila/", views.fila, name="fila"),
    path("fila/<int:pk>/iniciar/", views.iniciar_analise, name="iniciar_analise"),
    path("fila/<int:pk>/analisar/", views.analisar, name="analisar"),
    path("painel/", views.painel, name="painel"),
]
