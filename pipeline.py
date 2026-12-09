"""Reconstrói o banco e o painel a partir dos CSVs oficiais. Python 3.10+."""
import argparse
import csv
import hashlib
import json
import sqlite3
import tempfile
import urllib.request
import zipfile
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REV = "d9e49802f3e92d09ee94ab9ccc5e457f207a8959"
ARCHIVE = f"https://github.com/olist/work-at-olist-data/archive/{REV}.zip"
TABLES = ["orders", "customers", "order_payments", "order_reviews", "order_items",
          "products", "sellers", "geolocation", "product_category_name_translation"]
REGIONS = {"Norte": "AC AM AP PA RO RR TO", "Nordeste": "AL BA CE MA PB PE PI RN SE",
           "Centro-Oeste": "DF GO MS MT", "Sudeste": "ES MG RJ SP", "Sul": "PR RS SC"}


def filename(table):
    return f"olist_{table}_dataset.csv" if table != TABLES[-1] else table + ".csv"


def load_files(conn, raw):
    manifest = []
    for table in TABLES:
        path = raw / filename(table)
        with path.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.reader(source)
            columns = next(reader)
            if not all(col.isidentifier() for col in columns):
                raise ValueError(f"Cabeçalho inválido em {path.name}")
            conn.execute(f'CREATE TABLE {table} (' + ', '.join(f'"{c}" TEXT' for c in columns) + ')')
            values = (tuple(value.strip() or None for value in row) for row in reader)
            conn.executemany(f'INSERT INTO {table} VALUES (' + ','.join('?' for _ in columns) + ')', values)
        manifest.append(dict(arquivo=path.name, linhas=conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],
                             sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    return manifest


def money(value):
    exact = Decimal(value) * 100
    if exact != exact.to_integral_value() or exact < 0:
        raise ValueError(f"Pagamento inválido: {value}")
    return int(exact)


def rows(conn, sql):
    return [dict(row) for row in conn.execute(sql)]


def metrics(conn):
    def one(sql):
        return conn.execute(sql).fetchone()[0]
    checks = {
        "pedidos": "SELECT COUNT(*) FROM orders",
        "entregues": "SELECT COUNT(*) FROM pedido_entregue",
        "pedidos_rfm": "SELECT SUM(frequencia) FROM cliente_rfm",
        "clientes": "SELECT COUNT(*) FROM cliente_rfm",
        "centavos": "SELECT SUM(monetario) FROM cliente_rfm",
        "recompra": "SELECT COUNT(*) FROM cliente_rfm WHERE frequencia > 1",
        "inativos": "SELECT COUNT(*) FROM cliente_rfm WHERE recencia > 90",
        "pagamento_ausente": "SELECT COUNT(*) FROM pedido_entregue WHERE pago_centavos IS NULL",
        "entregues_sem_nota": "SELECT COUNT(*) FROM pedido_entregue WHERE nota IS NULL",
        "entregues_sem_prazo": "SELECT COUNT(*) FROM pedido_entregue WHERE atraso IS NULL",
        "notas_invalidas": "SELECT COUNT(*) FROM order_reviews WHERE review_score IS NULL OR review_score NOT IN ('1','2','3','4','5')",
        "multiplos_pagamentos": "SELECT COUNT(*) FROM (SELECT order_id FROM order_payments GROUP BY 1 HAVING COUNT(*) > 1)",
        "multiplas_avaliacoes": "SELECT COUNT(*) FROM (SELECT order_id FROM order_reviews GROUP BY 1 HAVING COUNT(*) > 1)",
        "geoloc_duplicadas": "SELECT (SELECT COUNT(*) FROM geolocation) - COUNT(*) FROM (SELECT DISTINCT * FROM geolocation)",
        "inicio": "SELECT MIN(compra) FROM pedido_entregue",
        "ultima_compra_entregue": "SELECT MAX(compra) FROM pedido_entregue",
        "corte": "SELECT MAX(DATE(order_purchase_timestamp)) FROM orders",
    }
    audit = {key: one(sql) for key, sql in checks.items()}
    reconciliations = [
        ("Pedidos entregues no join", audit["entregues"], one("SELECT COUNT(*) FROM orders WHERE order_status='delivered'")),
        ("Pedidos na carteira", audit["pedidos_rfm"], audit["entregues"] - audit["pagamento_ausente"]),
        ("Valor pago em centavos", audit["centavos"], one("""SELECT SUM(centavos(p.payment_value)) FROM order_payments p
            JOIN orders o USING(order_id) WHERE o.order_status='delivered'""")),
        ("IDs estáveis e datas de compra presentes", one("""SELECT COUNT(*) FROM pedido_entregue
            WHERE customer_unique_id IS NULL OR compra IS NULL"""), 0),
        ("Formato das datas de análise", one("""SELECT COUNT(*) FROM orders WHERE DATE(order_purchase_timestamp) IS NULL
            OR (order_delivered_customer_date IS NOT NULL AND DATE(order_delivered_customer_date) IS NULL)
            OR (order_estimated_delivery_date IS NOT NULL AND DATE(order_estimated_delivery_date) IS NULL)"""), 0),
    ]
    for label, actual, expected in reconciliations:
        if actual != expected:
            raise ValueError(f"{label}: encontrado {actual}, esperado {expected}")
    portfolio = rows(conn, """SELECT segmento, recencia > 90 AS inativo, COUNT(*) AS clientes,
        SUM(frequencia) AS pedidos, SUM(monetario) AS centavos, SUM(frequencia > 1) AS recorrentes
        FROM cliente_rfm GROUP BY segmento, inativo""")
    delays = rows(conn, """SELECT uf, faixa, COUNT(*) AS pedidos, COUNT(nota) AS avaliados,
        COALESCE(SUM(nota),0) AS pontos FROM entrega GROUP BY uf, faixa""")
    lookup = {uf: region for region, states in REGIONS.items() for uf in states.split()}
    for row in delays:
        row["regiao"] = lookup.get(row["uf"], "Sem região")
    return dict(audit=audit, carteira=portfolio, entregas=delays)


def export_csv(path, data):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=data[0].keys())
        writer.writeheader()
        writer.writerows(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=ROOT/"data/raw")
    parser.add_argument("--baixar", action="store_true", help="Baixa a versão oficial usada no estudo.")
    args = parser.parse_args()
    raw = args.raw
    output = ROOT / "resultados"
    output.mkdir(exist_ok=True)
    (ROOT / "data").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"data") as temp:
        stage = Path(temp)
        if args.baixar:
            archive = stage / "origem.zip"
            urllib.request.urlretrieve(ARCHIVE, archive)
            raw.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(archive) as z:
                for table in TABLES:
                    name = filename(table)
                    (raw / name).write_bytes(z.read(f"work-at-olist-data-{REV}/datasets/{name}"))
        db = stage/"olist.sqlite"
        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        conn.create_function("centavos", 1, money)
        try:
            manifest = load_files(conn, raw)
            conn.executescript((ROOT/"sql/modelo.sql").read_text(encoding="utf-8"))
            data = metrics(conn)
            conn.commit()
        finally:
            conn.close()
        encoded = json.dumps(data, ensure_ascii=False, indent=2)
        (stage/"indicadores.json").write_text(encoded, encoding="utf-8")
        for name, entries in [("segmentos",data["carteira"]), ("entregas",data["entregas"]), ("manifesto",manifest)]:
            export_csv(stage/(name+".csv"), entries)
        template = (ROOT/"dashboard/modelo.html").read_text(encoding="utf-8")
        (stage/"index.html").write_text(template.replace("__DADOS__",encoded), encoding="utf-8")
        db.replace(ROOT/"data/olist.sqlite")
        for name in ("indicadores.json","segmentos.csv","entregas.csv","manifesto.csv"):
            (stage/name).replace(output/name)
        (ROOT/"docs").mkdir(exist_ok=True)
        (stage/"index.html").replace(ROOT/"docs/index.html")
    print(json.dumps(data["audit"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

