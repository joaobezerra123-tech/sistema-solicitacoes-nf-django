# Sistema de Solicitação e Acompanhamento de Lançamento de Notas Fiscais — versão Django

Protótipo executável do projeto de Engenharia de Software (UFRN, Unidade III), migrado do Streamlit para
**Django + PostgreSQL**, com deploy no **Render**. A versão Streamlit continua no ar como reserva:
https://sistema-solicitacoes-nf.streamlit.app/

## Casos de uso implementados
| UC | Função | Perfil |
|----|--------|--------|
| UC01 | Autenticar-se (bloqueio após 5 tentativas, sessão de 30 min) | Todos |
| UC02 | Redefinir senha (tela) | Todos |
| UC03/UC04 | Cadastrar solicitação com anexos, conferência e protocolo | Solicitante |
| UC05–UC07 | Consultar, filtrar e ver detalhes/histórico | Todos (RN06) |
| UC08 | Corrigir pendência e reenviar | Solicitante |
| UC09/UC10 | Fila de análise com prazo de 2 dias úteis; registrar pendência ou concluir | Responsável |

## Usuários de demonstração
| Perfil | E-mail | Senha |
|--------|--------|-------|
| Solicitante | solicitante@empresa.com | Solic@2026 |
| Solicitante (outro) | carlos@empresa.com | Carlos@2026 |
| Responsável pelo lançamento | responsavel@empresa.com | Resp@2026 |
| Gestor | gestor@empresa.com | Gest@2026 |

## Estrutura
```
config/                 configurações do projeto (settings, urls, wsgi)
solicitacoes/
  regras.py             regras puras (RN01, RN02, RN10...) — sem banco
  models.py             modelo de dados = diagrama de classes de domínio
  services.py           casos de uso e regras que dependem do banco
  forms.py / views.py   telas e validações de entrada
  templates/ static/    interface
  management/commands/popular_demo.py   dados de demonstração
  tests.py              testes automatizados
render.yaml / build.sh  deploy no Render
```

## Rodar localmente
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py popular_demo
python manage.py runserver
```
Sem a variável `DATABASE_URL`, usa SQLite (`db.sqlite3`). Testes: `python manage.py test`.

## Deploy no Render (Blueprint)
1. Suba este repositório no GitHub.
2. No Render: **New → Blueprint**, escolha o repositório e confirme. O `render.yaml` cria o Postgres e o serviço web.
3. O `build.sh` instala as dependências, cria as tabelas (`migrate`) e popula a demonstração.
4. (Opcional) Para usar o `/admin`, defina a variável `ADMIN_PASSWORD` no serviço e faça um novo deploy
   em um banco vazio, ou crie o usuário pelo Shell do Render: `python manage.py createsuperuser`.

Observações do plano gratuito: o serviço "dorme" após 15 min sem uso (o primeiro acesso demora ~1 min) e o
Postgres gratuito expira em 30 dias — depois disso, basta criar outro pelo Blueprint.
