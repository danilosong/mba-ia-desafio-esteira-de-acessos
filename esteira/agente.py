"""O agente que lê o pedido do RH.

Ele só transforma texto livre em um pedido estruturado (output schema). Não
decide acesso nenhum: a conferência no diretório é refeita em código
(`workflow.validar_pedido`) e a lista de acessos sai de `politica.py`.
"""

from typing import Literal

from google.adk.agents import LlmAgent
from google.genai import types
from pydantic import BaseModel, Field

from esteira.config import MODELO
from esteira.diretorio import toolset_do_diretorio


class PedidoExtraido(BaseModel):
    tipo: Literal["admissao", "desligamento"] | None = Field(
        None, description="admissao ou desligamento; null se o texto não deixar claro"
    )
    pessoa: str | None = Field(None, description="nome completo da pessoa, como escrito; null se ausente")
    time: str | None = Field(None, description="time exatamente como citado no texto; null se ausente")
    cargo: str | None = Field(None, description="id do cargo no diretório (ex.: engenheiro-de-software); null se ausente")
    nivel: str | None = Field(None, description="junior, pleno ou senior; null se ausente")


INSTRUCAO = """\
Você lê pedidos do RH da Nimbus, escritos em português, e devolve um pedido estruturado.

O texto pode trazer o pedido original seguido de perguntas feitas ao RH e das respostas.
Considere tudo junto: uma resposta do RH completa ou corrige o pedido original.

Regras:
- tipo: "admissao" para entrada/contratação/admissão; "desligamento" para saída/demissão/desligamento.
- pessoa: nome completo como escrito no texto.
- time: copie o nome do time exatamente como o RH escreveu (ex.: "Risco", "Jurídico").
  NÃO troque por outro time parecido e NÃO invente: se o texto não cita time, use null.
  A conferência do time é feita depois pelo sistema.
- cargo: use a ferramenta listar_cargos e devolva o id do cargo correspondente, ignorando
  o gênero da palavra (engenheira de software -> engenheiro-de-software). Se o texto não
  citar cargo, ou citar um cargo que não está na lista, devolva o texto citado ou null.
- nivel: junior, pleno ou senior, ignorando gênero e acento (plena -> pleno, sênior -> senior).
  Se ausente, null.
- No desligamento, só tipo e pessoa importam; time, cargo e nivel ficam null.
- Nunca preencha um campo que o texto não informa. Datas de início ou de saída não são campos.
Responda apenas com o objeto estruturado.
"""


def criar_interprete() -> LlmAgent:
    return LlmAgent(
        name="interprete_pedido",
        model=MODELO,
        description="Transforma o pedido do RH em texto livre em um pedido estruturado.",
        instruction=INSTRUCAO,
        tools=[toolset_do_diretorio()],
        output_schema=PedidoExtraido,
        include_contents="none",
        generate_content_config=types.GenerateContentConfig(
            temperature=0,
            http_options=types.HttpOptions(
                retry_options=types.HttpRetryOptions(attempts=6, initial_delay=2.0, max_delay=30.0)
            ),
        ),
    )
