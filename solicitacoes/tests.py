"""Testes das regras de negócio e dos fluxos principais.  Rode com:  python manage.py test"""
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import regras, services
from .models import Perfil, Solicitacao, Fornecedor, EmpresaParque

TZ = ZoneInfo("America/Sao_Paulo")


class RegrasPurasTest(TestCase):
    def test_normaliza_nota(self):
        self.assertEqual(regras.normalizar_nota(" nf-001024 "), regras.normalizar_nota("NF 1024"))

    def test_anexo_formato_e_tamanho(self):
        self.assertIsNone(regras.erro_anexo("nota.pdf", 1000))
        self.assertIsNotNone(regras.erro_anexo("nota.exe", 1000))
        self.assertIsNotNone(regras.erro_anexo("nota.pdf", regras.TAMANHO_MAX_ANEXO + 1))

    def test_dias_uteis_pula_fim_de_semana(self):
        sexta = datetime(2026, 11, 27, 10, 0, tzinfo=TZ)
        self.assertEqual(regras.somar_dias_uteis(sexta, 2).weekday(), 1)   # terça


class FluxoTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("popular_demo", verbosity=0)

    def entrar(self, email, senha):
        return self.client.post(reverse("login"), {"email": email, "senha": senha})

    def test_demo_criada(self):
        self.assertEqual(Solicitacao.objects.count(), 5)
        self.assertEqual(Perfil.objects.count(), 4)

    def test_login_invalido_e_bloqueio(self):
        for _ in range(regras.MAX_TENTATIVAS):
            r = self.entrar("solicitante@empresa.com", "errada")
        self.assertContains(r, "bloqueado")
        r = self.entrar("solicitante@empresa.com", "Solic@2026")        # nem a senha certa entra
        self.assertContains(r, "bloqueado")

    def test_rn06_solicitante_ve_so_as_suas(self):
        self.entrar("solicitante@empresa.com", "Solic@2026")
        r = self.client.get(reverse("consulta"))
        self.assertEqual(len(r.context["lista"]), 3)
        self.assertEqual(self.client.get(reverse("fila")).status_code, 302)   # sem acesso à fila

    def test_rn03_nota_duplicada(self):
        f = Fornecedor.objects.get(razao_social="Alfa Materiais")
        self.assertIsNotNone(services.buscar_duplicada(f, "nf 1024"))

    def test_cadastro_completo(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.entrar("solicitante@empresa.com", "Solic@2026")
        emp = EmpresaParque.objects.first()
        dados = {"fornecedor": Fornecedor.objects.first().pk, "regional": emp.regional_id, "empresa": emp.pk,
                 "contrato": "4600099999", "escopo": "Teste", "orcamento": "OPEX", "numero_nota": "NF-9999",
                 "valor_total": "10.50", "data_recebimento": timezone.localdate().isoformat(),
                 "anexos": SimpleUploadedFile("nf.pdf", b"%PDF teste", content_type="application/pdf")}
        r = self.client.post(reverse("nova"), dados)
        self.assertRedirects(r, reverse("conferencia"))
        r = self.client.post(reverse("conferencia"))
        s = Solicitacao.objects.get(numero_nota="NF-9999")
        self.assertRedirects(r, reverse("confirmacao", args=[s.pk]))
        self.assertEqual(s.status, Solicitacao.AGUARDANDO)
        self.assertEqual(s.anexos.count(), 1)
        self.assertEqual(s.historico.count(), 1)

    def test_rn11_pendencia_exige_descricao(self):
        s = Solicitacao.objects.filter(status=Solicitacao.EM_ANALISE).first()
        resp = Perfil.objects.get(tipo=Perfil.RESPONSAVEL).usuario
        with self.assertRaises(services.RegraViolada):
            services.atualizar_status(s, Solicitacao.PENDENTE, resp, "")

    def test_rn07_transicao_invalida(self):
        s = Solicitacao.objects.filter(status=Solicitacao.CONCLUIDA).first()
        resp = Perfil.objects.get(tipo=Perfil.RESPONSAVEL).usuario
        with self.assertRaises(services.RegraViolada):
            services.atualizar_status(s, Solicitacao.EM_ANALISE, resp)

    def test_correcao_reinicia_prazo(self):
        s = Solicitacao.objects.get(status=Solicitacao.PENDENTE)
        antes = s.entrada_fila
        services.reenviar_correcao(s, s.solicitante, "XML anexado.", [])
        s.refresh_from_db()
        self.assertEqual(s.status, Solicitacao.EM_ANALISE)
        self.assertGreater(s.entrada_fila, antes)
        self.assertIsNone(s.pendencia_aberta())

    def test_rn10_atraso(self):
        s = Solicitacao.objects.get(numero_nota="NF-2050")             # entrou na fila há 6 dias
        self.assertTrue(s.esta_em_atraso())
        s2 = Solicitacao.objects.get(numero_nota="NF-3301")            # há 3 horas
        self.assertFalse(s2.esta_em_atraso())

    def test_fila_ordenada_por_prazo(self):
        fila = services.fila_de_analise()
        prazos = [x.prazo_analise() for x in fila]
        self.assertEqual(prazos, sorted(prazos))
        self.assertTrue(all(x.status in (Solicitacao.AGUARDANDO, Solicitacao.EM_ANALISE) for x in fila))

    def test_paginas_abrem_para_cada_perfil(self):
        for email, senha, urls in [
            ("solicitante@empresa.com", "Solic@2026", ["inicio", "nova", "consulta"]),
            ("responsavel@empresa.com", "Resp@2026", ["inicio", "fila", "consulta"]),
            ("gestor@empresa.com", "Gest@2026", ["inicio", "consulta", "painel"]),
        ]:
            self.client.logout()
            self.entrar(email, senha)
            for nome in urls:
                self.assertEqual(self.client.get(reverse(nome)).status_code, 200, f"{email} {nome}")
