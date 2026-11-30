from django import forms
from django.utils import timezone

from . import regras
from .models import EmpresaParque, Fornecedor, Regional, Solicitacao
from .services import buscar_duplicada


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    """Campo de vários arquivos (receita da documentação do Django)."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"accept": ".pdf,.xml,.jpg,.jpeg,.png"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single = super().clean
        if isinstance(data, (list, tuple)):
            return [single(d, initial) for d in data if d]
        return [single(data, initial)] if data else []


def validar_arquivos(arquivos):
    for f in arquivos:
        erro = regras.erro_anexo(f.name, f.size)
        if erro:
            raise forms.ValidationError(erro)
    return arquivos


class LoginForm(forms.Form):
    email = forms.CharField(label="E-mail corporativo",
                            widget=forms.EmailInput(attrs={"placeholder": "nome@empresa.com", "autofocus": True}))
    senha = forms.CharField(label="Senha", widget=forms.PasswordInput)


class RedefinirSenhaForm(forms.Form):
    email = forms.EmailField(label="E-mail corporativo")


class SolicitacaoForm(forms.Form):
    """UC03: campos obrigatórios (RN01), valor e data (RN04), anexos (RN02), duplicidade (RN03)."""
    fornecedor = forms.ModelChoiceField(Fornecedor.objects.all(), label="Fornecedor",
                                        empty_label="Selecione o fornecedor")
    regional = forms.ModelChoiceField(Regional.objects.all(), label="Regional", empty_label="Selecione a regional")
    empresa = forms.ModelChoiceField(EmpresaParque.objects.select_related("regional"), label="Empresa / Parque",
                                     empty_label="Selecione a empresa ou parque")
    contrato = forms.CharField(label="Contrato SAP", max_length=30,
                               widget=forms.TextInput(attrs={"placeholder": "Número do contrato"}))
    escopo = forms.CharField(label="Escopo da contratação",
                             widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Descrição do objeto contratado"}))
    orcamento = forms.ChoiceField(label="Orçamento", choices=Solicitacao.ORCAMENTOS, widget=forms.RadioSelect)
    numero_nota = forms.CharField(label="Número da nota", max_length=30,
                                  widget=forms.TextInput(attrs={"placeholder": "Ex.: NF-000123"}))
    valor_total = forms.DecimalField(label="Valor total (R$)", max_digits=12, decimal_places=2,
                                     widget=forms.NumberInput(attrs={"step": "0.01", "placeholder": "0,00"}))
    data_recebimento = forms.DateField(label="Data de recebimento",
                                       widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                                       input_formats=["%Y-%m-%d", "%d/%m/%Y"])
    observacoes = forms.CharField(label="Observações", required=False,
                                  widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Informações complementares"}))
    anexos = MultipleFileField(label="Documentos / anexos", required=False,
                               help_text="PDF, XML, JPG ou PNG – até 10 MB por arquivo (RN02)")

    def __init__(self, *args, anexos_guardados=0, **kwargs):
        super().__init__(*args, **kwargs)
        self.anexos_guardados = anexos_guardados   # anexos já enviados antes de "Voltar e editar"

    def clean_valor_total(self):
        v = self.cleaned_data["valor_total"]
        if v is not None and v <= 0:
            raise forms.ValidationError("O valor total deve ser maior que zero.")
        return v

    def clean_data_recebimento(self):
        d = self.cleaned_data["data_recebimento"]
        if d and d > timezone.localdate():
            raise forms.ValidationError("A data de recebimento não pode ser futura.")
        return d

    def clean_anexos(self):
        arquivos = validar_arquivos(self.cleaned_data.get("anexos") or [])
        if not arquivos and not self.anexos_guardados:
            raise forms.ValidationError("Anexe ao menos um documento (PDF, XML, JPG ou PNG).")
        return arquivos

    def clean(self):
        dados = super().clean()
        regional, empresa = dados.get("regional"), dados.get("empresa")
        if regional and empresa and empresa.regional_id != regional.pk:
            self.add_error("empresa", "Escolha uma empresa ou parque da regional selecionada.")
        forn, nota = dados.get("fornecedor"), dados.get("numero_nota")
        if forn and nota:
            dup = buscar_duplicada(forn, nota)
            if dup:
                self.add_error("numero_nota", f"Já existe a solicitação {dup.protocolo} para a nota "
                                              f"{dup.numero_nota} do fornecedor {dup.fornecedor}.")
        return dados


class FiltroForm(forms.Form):
    fornecedor = forms.ModelChoiceField(Fornecedor.objects.all(), required=False, empty_label="Todos")
    status = forms.ChoiceField(choices=[("", "Todos")] + Solicitacao.STATUS, required=False)
    busca = forms.CharField(required=False, label="Buscar nota ou protocolo",
                            widget=forms.TextInput(attrs={"placeholder": "Ex.: SOL-0001 ou NF-1024"}))


class AnaliseForm(forms.Form):
    decisao = forms.ChoiceField(label="Resultado da análise", widget=forms.RadioSelect,
                                choices=[("PENDENTE", "Registrar pendência"), ("CONCLUIDA", "Concluir lançamento")],
                                initial="PENDENTE")
    comentario = forms.CharField(label="Descrição da pendência / observação", required=False,
                                 widget=forms.Textarea(attrs={"rows": 3,
                                                              "placeholder": "Obrigatória para pendência (RN11)"}))


class CorrecaoForm(forms.Form):
    comentario = forms.CharField(label="O que foi corrigido?",
                                 widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Ex.: XML da nota anexado."}))
    anexos = MultipleFileField(label="Novos documentos (opcional)", required=False)

    def clean_anexos(self):
        return validar_arquivos(self.cleaned_data.get("anexos") or [])
