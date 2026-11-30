import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Fornecedor",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("razao_social", models.CharField(max_length=120, unique=True)),
                ("cnpj", models.CharField(blank=True, max_length=20, null=True, unique=True)),
            ],
            options={"ordering": ["razao_social"]},
        ),
        migrations.CreateModel(
            name="Regional",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nome", models.CharField(max_length=60, unique=True)),
            ],
            options={"ordering": ["nome"]},
        ),
        migrations.CreateModel(
            name="EmpresaParque",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nome", models.CharField(max_length=120, unique=True)),
                ("regional", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="empresas",
                                               to="solicitacoes.regional")),
            ],
            options={"ordering": ["nome"]},
        ),
        migrations.CreateModel(
            name="ContratoSAP",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("numero", models.CharField(max_length=30)),
                ("escopo", models.TextField()),
                ("fornecedor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="contratos",
                                                 to="solicitacoes.fornecedor")),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("fornecedor", "numero"), name="contrato_unico_por_fornecedor"),
                ],
            },
        ),
        migrations.CreateModel(
            name="Perfil",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("tipo", models.CharField(choices=[("SOLICITANTE", "Solicitante"),
                                                   ("RESPONSAVEL", "Responsável pelo lançamento"),
                                                   ("GESTOR", "Gestor")], max_length=20)),
                ("tentativas_falhas", models.PositiveSmallIntegerField(default=0)),
                ("bloqueado_ate", models.DateTimeField(blank=True, null=True)),
                ("usuario", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="perfil",
                                                 to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="Solicitacao",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("orcamento", models.CharField(choices=[("OPEX", "OPEX"), ("CAPEX", "CAPEX")], max_length=5)),
                ("numero_nota", models.CharField(max_length=30)),
                ("nota_normalizada", models.CharField(max_length=30)),
                ("valor_total", models.DecimalField(decimal_places=2, max_digits=12)),
                ("data_recebimento", models.DateField()),
                ("observacoes", models.TextField(blank=True)),
                ("status", models.CharField(choices=[("AGUARDANDO", "Aguardando análise"), ("EM_ANALISE", "Em análise"),
                                                     ("PENDENTE", "Pendente"), ("CONCLUIDA", "Concluída")],
                                            default="AGUARDANDO", max_length=20)),
                ("data_abertura", models.DateTimeField(default=django.utils.timezone.now)),
                ("entrada_fila", models.DateTimeField(default=django.utils.timezone.now)),
                ("contrato", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="solicitacoes",
                                               to="solicitacoes.contratosap")),
                ("empresa", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="solicitacoes",
                                              to="solicitacoes.empresaparque")),
                ("fornecedor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                                                 related_name="solicitacoes", to="solicitacoes.fornecedor")),
                ("responsavel", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                  related_name="solicitacoes_analisadas",
                                                  to=settings.AUTH_USER_MODEL)),
                ("solicitante", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                                                  related_name="solicitacoes_abertas", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["-id"],
                "indexes": [models.Index(fields=["status"], name="ix_solicitacao_status")],
                "constraints": [
                    models.UniqueConstraint(fields=("fornecedor", "nota_normalizada"),
                                            name="rn03_nota_unica_por_fornecedor"),
                    models.CheckConstraint(condition=models.Q(("valor_total__gt", 0)), name="rn04_valor_positivo"),
                    models.CheckConstraint(
                        condition=models.Q(("status__in", ["AGUARDANDO", "EM_ANALISE", "PENDENTE", "CONCLUIDA"])),
                        name="rn08_status_valido"),
                ],
            },
        ),
        migrations.CreateModel(
            name="Anexo",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nome_arquivo", models.CharField(max_length=200)),
                ("tipo", models.CharField(blank=True, max_length=100)),
                ("tamanho_bytes", models.PositiveIntegerField()),
                ("conteudo", models.BinaryField()),
                ("data_envio", models.DateTimeField(default=django.utils.timezone.now)),
                ("solicitacao", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="anexos",
                                                  to="solicitacoes.solicitacao")),
            ],
            options={
                "ordering": ["id"],
                "constraints": [
                    models.CheckConstraint(condition=models.Q(("tamanho_bytes__lte", 10485760)),
                                           name="rn02_anexo_ate_10mb"),
                ],
            },
        ),
        migrations.CreateModel(
            name="HistoricoAndamento",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("data_hora", models.DateTimeField(default=django.utils.timezone.now)),
                ("status_anterior", models.CharField(blank=True, max_length=20)),
                ("status_novo", models.CharField(max_length=20)),
                ("comentario", models.TextField(blank=True)),
                ("autor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="andamentos",
                                            to=settings.AUTH_USER_MODEL)),
                ("solicitacao", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="historico",
                                                  to="solicitacoes.solicitacao")),
            ],
            options={"ordering": ["data_hora", "id"]},
        ),
        migrations.CreateModel(
            name="Pendencia",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("descricao", models.TextField()),
                ("data_abertura", models.DateTimeField(default=django.utils.timezone.now)),
                ("data_resolucao", models.DateTimeField(blank=True, null=True)),
                ("solicitacao", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="pendencias",
                                                  to="solicitacoes.solicitacao")),
            ],
            options={
                "ordering": ["id"],
                "constraints": [
                    models.CheckConstraint(condition=models.Q(("descricao", ""), _negated=True),
                                           name="rn11_pendencia_com_descricao"),
                ],
            },
        ),
    ]
