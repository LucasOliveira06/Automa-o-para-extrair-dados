import csv
from pathlib import Path


POSSIBLE_CNS_COLUMNS = {
    "cns",
    "codigo_cns",
    "código cns",
    "codigo cns",
    "cns do cartorio",
    "cns do cartório",
}


def normalize_cns(value: str) -> str:
    digits = "".join(character for character in str(value or "") if character.isdigit())
    if len(digits) != 6:
        raise ValueError(f"CNS inválido: {value!r}. O código deve ter 6 dígitos.")
    return digits


def format_cns(cns: str) -> str:
    normalized = normalize_cns(cns)
    return f"{normalized[:2]}.{normalized[2:5]}-{normalized[5:]}"


def read_cns_csv(path: Path) -> list[str]:
    if not path.exists():
        raise FileNotFoundError(f"Arquivo CSV não encontrado: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        first_line = csv_file.readline()
        csv_file.seek(0)
        first_cell = next(csv.reader([first_line]))[0].strip() if first_line.strip() else ""
        has_header = first_cell.lower() in POSSIBLE_CNS_COLUMNS or not first_cell.isdigit()

        if not has_header:
            return [normalize_cns(row[0]) for row in csv.reader(csv_file) if row and row[0].strip()]

        reader = csv.DictReader(csv_file)
        if not reader.fieldnames:
            return []

        normalized_columns = {column.strip().lower(): column for column in reader.fieldnames}
        selected_column = next(
            (normalized_columns[column] for column in POSSIBLE_CNS_COLUMNS if column in normalized_columns),
            reader.fieldnames[0],
        )

        return [
            normalize_cns(row[selected_column])
            for row in reader
            if row.get(selected_column, "").strip()
        ]
