"""Garantia 1: a política de acessos aplicada em código.

O modelo nunca escolhe acesso. A lista sai daqui, a partir do time e do nível
já conferidos no diretório, lendo `dados/politica.json`.
"""

import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Any

from esteira.config import CAMINHO_POLITICA

CATEGORIAS = ("times_github", "canais", "papeis_nuvem")


@lru_cache(maxsize=1)
def carregar_politica() -> dict[str, Any]:
    with CAMINHO_POLITICA.open(encoding="utf-8") as arquivo:
        return json.load(arquivo)


def _sem_repetir(itens: list[str]) -> list[str]:
    return list(dict.fromkeys(itens))


@dataclass
class Acessos:
    email: bool = False
    times_github: list[str] = field(default_factory=list)
    canais: list[str] = field(default_factory=list)
    papeis_nuvem: list[str] = field(default_factory=list)

    def como_dict(self) -> dict[str, Any]:
        return asdict(self)

    def vazio(self) -> bool:
        return not (self.email or self.times_github or self.canais or self.papeis_nuvem)


@dataclass
class PlanoAdmissao:
    """Acessos da pessoa separados entre os que saem já e os que dependem do gestor."""

    imediatos: Acessos
    sensiveis: Acessos

    def como_dict(self) -> dict[str, Any]:
        return {"imediatos": self.imediatos.como_dict(), "sensiveis": self.sensiveis.como_dict()}


def acessos_da_politica(time: str, nivel: str) -> Acessos:
    """Soma os blocos `todos`, `por_time[time]` e `por_nivel[nivel]`."""
    politica = carregar_politica()
    if time not in politica.get("por_time", {}):
        raise ValueError(f"time sem bloco na política: {time}")
    if nivel not in politica.get("por_nivel", {}):
        raise ValueError(f"nível sem bloco na política: {nivel}")
    camadas = (politica.get("todos", {}), politica["por_time"][time], politica["por_nivel"][nivel])
    return Acessos(
        email=any(camada.get("email", False) for camada in camadas),
        **{cat: _sem_repetir([item for c in camadas for item in c.get(cat, [])]) for cat in CATEGORIAS},
    )


def plano_de_admissao(time: str, nivel: str) -> PlanoAdmissao:
    """Separa os acessos da política entre imediatos e sensíveis (bloco `sensiveis`)."""
    acessos = acessos_da_politica(time, nivel)
    marcados = carregar_politica().get("sensiveis", {})
    imediatos = Acessos(email=acessos.email)
    sensiveis = Acessos(email=False)
    for cat in CATEGORIAS:
        for item in getattr(acessos, cat):
            destino = sensiveis if item in marcados.get(cat, []) else imediatos
            getattr(destino, cat).append(item)
    return PlanoAdmissao(imediatos=imediatos, sensiveis=sensiveis)


def universo_da_politica() -> Acessos:
    """Todos os times do GitHub e canais que aparecem em qualquer bloco da política.

    Usado no desligamento: a pessoa sai de todos eles, inclusive dos sensíveis.
    Papéis na nuvem não precisam disso, porque a nuvem lista por e-mail.
    """
    politica = carregar_politica()
    blocos = [politica.get("todos", {}), *politica.get("por_time", {}).values(), *politica.get("por_nivel", {}).values()]
    blocos.append(politica.get("sensiveis", {}))
    return Acessos(
        email=True,
        **{cat: _sem_repetir([item for b in blocos for item in b.get(cat, [])]) for cat in CATEGORIAS},
    )


def normalizar(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto.strip().casefold())
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def email_corporativo(nome_completo: str) -> str:
    """Regra 3: primeiro nome e último sobrenome, minúsculas, sem acentos, com ponto."""
    partes = [re.sub(r"[^a-z0-9]", "", normalizar(p)) for p in nome_completo.split()]
    partes = [p for p in partes if p]
    if len(partes) < 2:
        raise ValueError(f"nome incompleto para gerar e-mail: {nome_completo!r}")
    return f"{partes[0]}.{partes[-1]}@nimbus.dev"
