"""Cria usuários, cadastros de apoio e 5 solicitações de demonstração.

Só grava se o banco estiver vazio, então pode rodar a cada deploy:
    python manage.py popular_demo
"""
import os
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from solicitacoes import services
from solicitacoes.models import ContratoSAP, EmpresaParque, Fornecedor, HistoricoAndamento, Perfil, Regional, Solicitacao, Anexo

USUARIOS = [
    ("solicitante@empresa.com", "Ana", "Souza", Perfil.SOLICITANTE, "Solic@2026"),
    ("carlos@empresa.com", "Carlos", "Lima", Perfil.SOLICITANTE, "Carlos@2026"),
    ("responsavel@empresa.com", "Bruno", "Fiscal", Perfil.RESPONSAVEL, "Resp@2026"),
    ("gestor@empresa.com", "Gabriela", "Gestora", Perfil.GESTOR, "Gest@2026"),
]
FORNECEDORES = ["Alfa Materiais", "Beta Industrial", "Gama Elétrica", "Delta Ferragens"]
EMPRESAS = {
    "Nordeste": ["Parque Eólico Serra Azul", "Parque Solar Sertão"],
    "Sudeste": ["Unidade Campinas", "Parque Solar Vale Verde"],
    "Sul": ["Parque Eólico Litoral Sul"],
}
# solicitante, fornecedor, empresa, contrato, escopo, orçamento, nota, valor, horas desde a abertura, status final
SOLICITACOES = [
    ("solicitante@empresa.com", "Alfa Materiais", "Parque Eólico Serra Azul", "4600012345", "Fornecimento de cabos",
     "OPEX", "NF-1024", "5000.00", 26, Solicitacao.EM_ANALISE),
    ("solicitante@empresa.com", "Beta Industrial", "Parque Solar Sertão", "4600019876", "Peças de reposição",
     "CAPEX", "NF-1023", "3200.00", 4 * 24, Solicitacao.PENDENTE),
    ("solicitante@empresa.com", "Alfa Materiais", "Unidade Campinas", "4600012345", "Fornecimento de cabos",
     "OPEX", "NF-1019", "8000.00", 15 * 24, Solicitacao.CONCLUIDA),
    ("carlos@empresa.com", "Gama Elétrica", "Parque Eólico Litoral Sul", "4600033333", "Transformador auxiliar",
     "CAPEX", "NF-2050", "42750.90", 6 * 24, Solicitacao.AGUARDANDO),
    ("carlos@empresa.com", "Delta Ferragens", "Parque Solar Vale Verde", "4600044444", "Ferragens para estrutura",
     "OPEX", "NF-3301", "1890.00", 3, Solicitacao.AGUARDANDO),
]


class Command(BaseCommand):
    help = "Popula o banco com os dados de demonstração (apenas se estiver vazio)."

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        if Perfil.objects.exists():
            self.stdout.write("Banco já tem dados; nada a fazer.")
            return

        usuarios = {}
        for email, nome, sobrenome, tipo, senha in USUARIOS:
            u = User.objects.create_user(username=email, email=email, password=senha,
                                         first_name=nome, last_name=sobrenome)
            Perfil.objects.create(usuario=u, tipo=tipo)
            usuarios[email] = u

        senha_admin = os.environ.get("ADMIN_PASSWORD")
        if senha_admin and not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "admin@empresa.com", senha_admin)

        forn = {n: Fornecedor.objects.create(razao_social=n, cnpj=f"00.000.000/000{i}-0{i}")
                for i, n in enumerate(FORNECEDORES, start=1)}
        emp = {}
        for regional, nomes in EMPRESAS.items():
            r = Regional.objects.create(nome=regional)
            for n in nomes:
                emp[n] = EmpresaParque.objects.create(nome=n, regional=r)

        agora = timezone.now().replace(second=0, microsecond=0)
        resp = usuarios["responsavel@empresa.com"]
        for (sol, f, e, ctr, esc, orc, nf, valor, horas, status) in SOLICITACOES:
            abertura = agora - timedelta(hours=horas)
            contrato, _ = ContratoSAP.objects.get_or_create(fornecedor=forn[f], numero=ctr, defaults={"escopo": esc})
            s = Solicitacao.objects.create(
                solicitante=usuarios[sol], fornecedor=forn[f], contrato=contrato, empresa=emp[e], orcamento=orc,
                numero_nota=nf, valor_total=Decimal(valor),
                data_recebimento=timezone.localtime(abertura - timedelta(days=1)).date(),
                status=Solicitacao.AGUARDANDO, data_abertura=abertura, entrada_fila=abertura)
            Anexo.objects.create(solicitacao=s, nome_arquivo=f"{nf.lower()}.pdf", tipo="application/pdf",
                                 tamanho_bytes=len(b"%PDF demo"), conteudo=b"%PDF demo", data_envio=abertura)
            HistoricoAndamento.objects.create(solicitacao=s, autor=usuarios[sol], data_hora=abertura,
                                              status_novo=Solicitacao.AGUARDANDO, comentario="Solicitação registrada.")
            if status != Solicitacao.AGUARDANDO:
                services.atualizar_status(s, Solicitacao.EM_ANALISE, resp, momento=abertura + timedelta(hours=2))
            if status == Solicitacao.PENDENTE:
                services.atualizar_status(s, Solicitacao.PENDENTE, resp, "Anexar o XML da nota fiscal.",
                                          momento=abertura + timedelta(hours=20))
            if status == Solicitacao.CONCLUIDA:
                services.atualizar_status(s, Solicitacao.CONCLUIDA, resp, momento=abertura + timedelta(days=1))

        self.stdout.write(self.style.SUCCESS("Dados de demonstração criados: 4 usuários e 5 solicitações."))
