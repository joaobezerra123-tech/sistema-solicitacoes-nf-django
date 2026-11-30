"""Models derivados do diagrama de classes de domínio (seção 8 do documento)."""
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from . import regras


class Perfil(models.Model):
    """Perfil do usuário (RN06) e controle de tentativas de login (RN09)."""
    SOLICITANTE = "SOLICITANTE"
    RESPONSAVEL = "RESPONSAVEL"
    GESTOR = "GESTOR"
    TIPOS = [
        (SOLICITANTE, "Solicitante"),
        (RESPONSAVEL, "Responsável pelo lançamento"),
        (GESTOR, "Gestor"),
    ]

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil")
    tipo = models.CharField(max_length=20, choices=TIPOS)
    tentativas_falhas = models.PositiveSmallIntegerField(default=0)
    bloqueado_ate = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.usuario.username} ({self.get_tipo_display()})"


class Fornecedor(models.Model):
    razao_social = models.CharField(max_length=120, unique=True)
    cnpj = models.CharField(max_length=20, unique=True, null=True, blank=True)

    class Meta:
        ordering = ["razao_social"]

    def __str__(self):
        return self.razao_social


class Regional(models.Model):
    nome = models.CharField(max_length=60, unique=True)

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class EmpresaParque(models.Model):
    nome = models.CharField(max_length=120, unique=True)
    regional = models.ForeignKey(Regional, on_delete=models.PROTECT, related_name="empresas")

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class ContratoSAP(models.Model):
    numero = models.CharField(max_length=30)
    escopo = models.TextField()
    fornecedor = models.ForeignKey(Fornecedor, on_delete=models.PROTECT, related_name="contratos")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["fornecedor", "numero"], name="contrato_unico_por_fornecedor"),
        ]

    def __str__(self):
        return self.numero


class Solicitacao(models.Model):
    """Solicitação de lançamento. A NotaFiscal (composição 1 para 1) fica na mesma tabela."""
    AGUARDANDO = "AGUARDANDO"
    EM_ANALISE = "EM_ANALISE"
    PENDENTE = "PENDENTE"
    CONCLUIDA = "CONCLUIDA"
    STATUS = [
        (AGUARDANDO, "Aguardando análise"),
        (EM_ANALISE, "Em análise"),
        (PENDENTE, "Pendente"),
        (CONCLUIDA, "Concluída"),
    ]
    COM_RESPONSAVEL = (AGUARDANDO, EM_ANALISE)   # contam prazo (RN10)
    ORCAMENTOS = [("OPEX", "OPEX"), ("CAPEX", "CAPEX")]

    solicitante = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                    related_name="solicitacoes_abertas")
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="solicitacoes_analisadas")
    fornecedor = models.ForeignKey(Fornecedor, on_delete=models.PROTECT, related_name="solicitacoes")
    contrato = models.ForeignKey(ContratoSAP, on_delete=models.PROTECT, related_name="solicitacoes")
    empresa = models.ForeignKey(EmpresaParque, on_delete=models.PROTECT, related_name="solicitacoes")
    orcamento = models.CharField(max_length=5, choices=ORCAMENTOS)
    numero_nota = models.CharField(max_length=30)
    nota_normalizada = models.CharField(max_length=30)
    valor_total = models.DecimalField(max_digits=12, decimal_places=2)
    data_recebimento = models.DateField()
    observacoes = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default=AGUARDANDO)
    data_abertura = models.DateTimeField(default=timezone.now)
    entrada_fila = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["status"], name="ix_solicitacao_status")]
        constraints = [
            models.UniqueConstraint(fields=["fornecedor", "nota_normalizada"], name="rn03_nota_unica_por_fornecedor"),
            models.CheckConstraint(condition=Q(valor_total__gt=0), name="rn04_valor_positivo"),
            models.CheckConstraint(condition=Q(status__in=["AGUARDANDO", "EM_ANALISE", "PENDENTE", "CONCLUIDA"]),
                                   name="rn08_status_valido"),
        ]

    def save(self, *args, **kwargs):
        self.nota_normalizada = regras.normalizar_nota(self.numero_nota)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.protocolo

    @property
    def protocolo(self):
        """RN05: SOL-NNNN a partir da chave sequencial do banco."""
        return f"SOL-{self.pk:04d}" if self.pk else "SOL-????"

    @property
    def regional(self):
        return self.empresa.regional

    def prazo_analise(self):
        """RN10: 2 dias úteis após a entrada na fila; None se não está com o Responsável."""
        if self.status not in self.COM_RESPONSAVEL:
            return None
        return regras.somar_dias_uteis(timezone.localtime(self.entrada_fila), regras.PRAZO_ANALISE_DIAS_UTEIS)

    def esta_em_atraso(self, momento=None):
        prazo = self.prazo_analise()
        return prazo is not None and timezone.localtime(momento or timezone.now()) > prazo

    def situacao(self):
        if self.status not in self.COM_RESPONSAVEL:
            return "—"
        return "Em atraso" if self.esta_em_atraso() else "No prazo"

    def pendencia_aberta(self):
        return self.pendencias.filter(data_resolucao__isnull=True).order_by("-data_abertura").first()

    @property
    def classe_status(self):
        return {"AGUARDANDO": "st-aguardando", "EM_ANALISE": "st-analise",
                "PENDENTE": "st-pendente", "CONCLUIDA": "st-concluida"}[self.status]


class Anexo(models.Model):
    solicitacao = models.ForeignKey(Solicitacao, on_delete=models.CASCADE, related_name="anexos")
    nome_arquivo = models.CharField(max_length=200)
    tipo = models.CharField(max_length=100, blank=True)
    tamanho_bytes = models.PositiveIntegerField()
    conteudo = models.BinaryField()
    data_envio = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=Q(tamanho_bytes__lte=10485760), name="rn02_anexo_ate_10mb"),
        ]

    def __str__(self):
        return self.nome_arquivo


class Pendencia(models.Model):
    solicitacao = models.ForeignKey(Solicitacao, on_delete=models.CASCADE, related_name="pendencias")
    descricao = models.TextField()
    data_abertura = models.DateTimeField(default=timezone.now)
    data_resolucao = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=~Q(descricao=""), name="rn11_pendencia_com_descricao"),
        ]

    @property
    def resolvida(self):
        return self.data_resolucao is not None


class HistoricoAndamento(models.Model):
    solicitacao = models.ForeignKey(Solicitacao, on_delete=models.CASCADE, related_name="historico")
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="andamentos")
    data_hora = models.DateTimeField(default=timezone.now)
    status_anterior = models.CharField(max_length=20, blank=True)
    status_novo = models.CharField(max_length=20)
    comentario = models.TextField(blank=True)

    class Meta:
        ordering = ["data_hora", "id"]

    def rotulo(self, codigo):
        return dict(Solicitacao.STATUS).get(codigo, "—") if codigo else "—"

    @property
    def de(self):
        return self.rotulo(self.status_anterior)

    @property
    def para(self):
        return self.rotulo(self.status_novo)
