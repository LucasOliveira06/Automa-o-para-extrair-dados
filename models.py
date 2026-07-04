from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class ServentiaData:
    denominacao: str | None
    codigo_cns: str
    nome_responsavel: str | None
    telefone_principal: str | None
    email: str | None
    quantidade_total_colaboradores: int | None

    def to_dict(self) -> dict[str, str | int | None]:
        return asdict(self)
