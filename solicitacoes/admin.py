from django.contrib import admin

from .models import (Anexo, ContratoSAP, EmpresaParque, Fornecedor, HistoricoAndamento, Pendencia, Perfil,
                     Regional, Solicitacao)


class AnexoInline(admin.TabularInline):
    model = Anexo
    fields = ("nome_arquivo", "tipo", "tamanho_bytes", "data_envio")
    readonly_fields = fields
    extra = 0


class HistoricoInline(admin.TabularInline):
    model = HistoricoAndamento
    extra = 0


class PendenciaInline(admin.TabularInline):
    model = Pendencia
    extra = 0


@admin.register(Solicitacao)
class SolicitacaoAdmin(admin.ModelAdmin):
    list_display = ("protocolo", "fornecedor", "numero_nota", "valor_total", "status", "solicitante", "entrada_fila")
    list_filter = ("status", "fornecedor", "orcamento")
    search_fields = ("numero_nota",)
    inlines = [AnexoInline, PendenciaInline, HistoricoInline]


@admin.register(Perfil)
class PerfilAdmin(admin.ModelAdmin):
    list_display = ("usuario", "tipo", "tentativas_falhas", "bloqueado_ate")


admin.site.register([Fornecedor, Regional, EmpresaParque, ContratoSAP])
