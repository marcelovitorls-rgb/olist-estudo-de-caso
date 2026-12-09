"""Gera um projeto Power BI portátil a partir dos agregados auditados."""
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT / "powerbi"
REPORT = PROJECT / "Olist.Report"
MODEL = PROJECT / "Olist.SemanticModel"
DEFINITION = REPORT / "definition"
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/"
DATA = json.loads((ROOT/"resultados/indicadores.json").read_text(encoding="utf-8"))


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def schema(part, version):
    return {"$schema": SCHEMA + part + "/" + version + "/schema.json"}


def dataset(name, records, measures):
    # #table embute somente agregados. O projeto pode ser aberto em outro computador.
    fields = records[0]
    columns = []
    types = []
    for field, value in fields.items():
        numeric = isinstance(value, int)
        columns.append(dict(name=field, sourceColumn=field, dataType="int64" if numeric else "string",
                            summarizeBy="none", lineageTag=str(uuid5(NAMESPACE_URL,name+"/"+field))))
        types.append(f'{field} = ' + ("Int64.Type" if numeric else "text"))
    literal = lambda x: str(x) if isinstance(x, int) else '"' + x.replace('"','""') + '"'
    values = ["{" + ", ".join(literal(row[key]) for key in fields) + "}" for row in records]
    expression = "#table(type table [" + ", ".join(types) + "], {" + ",\n".join(values) + "})"
    return dict(name=name, columns=columns, partitions=[dict(name=name, mode="import",
                source=dict(type="m", expression=expression.splitlines()))],
                measures=[dict(name=title, expression=dax, formatString=fmt)
                          for title,dax,fmt in measures])


def field(table, property_name, kind):
    expr = {kind: {"Expression":{"SourceRef":{"Entity":table}}, "Property":property_name}}
    return {"field":expr, "queryRef":table+"."+property_name, "nativeQueryRef":property_name}


def visual(page, key, kind, title, x, y, w, h, bindings):
    vid = uuid5(NAMESPACE_URL, page+"/"+key).hex[:20]
    state = {role: {"projections":[field(*entry) for entry in entries]} for role,entries in bindings.items()}
    config = dict(visualType=kind, query={"queryState":state},
                  visualContainerObjects={"title":[{"properties":{
                      "show":{"expr":{"Literal":{"Value":"true"}}},
                      "text":{"expr":{"Literal":{"Value":"'"+title+"'"}}}}}]})
    write(DEFINITION/"pages"/page/"visuals"/vid/"visual.json", {
        **schema("report/definition/visualContainer","2.1.0"),"name":vid,
        "position":dict(x=x,y=y,z=0,width=w,height=h),"visual":config})


def main():
    p1,p2 = "1cce543cc7db40ffbc01","2cce543cc7db40ffbc02"
    write(PROJECT/"Olist.pbip", {"$schema":"https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json","version":"1.0",
          "artifacts":[{"report":{"path":"Olist.Report"}}],"settings":{"enableAutoRecovery":True}})
    write(REPORT/"definition.pbir", {**schema("report/definitionProperties","2.0.0"),"version":"4.0",
          "datasetReference":{"byPath":{"path":"../Olist.SemanticModel"}}})
    write(MODEL/"definition.pbism", {"version":"1.0","settings":{}})
    wallet = [dict(Segmento=r["segmento"],Recencia="Mais de 90 dias" if r["inativo"] else "Até 90 dias",
                   Clientes=r["clientes"],Pedidos=r["pedidos"],Centavos=r["centavos"],
                   Recorrentes=r["recorrentes"]) for r in DATA["carteira"]]
    bands = ["No prazo","1–2 dias","3–7 dias","8+ dias"]
    delivery = [dict(Regiao=r["regiao"],UF=r["uf"],Faixa=r["faixa"],Ordem=bands.index(r["faixa"]),
                     Entregas=r["pedidos"],Atrasadas=r["pedidos"] if r["faixa"]!="No prazo" else 0,
                     Avaliados=r["avaliados"],Pontos=r["pontos"]) for r in DATA["entregas"]]
    currency = '"R$" #,##0.00'
    carteira = dataset("Carteira", wallet, [
        ("Valor pago","DIVIDE(SUM(Carteira[Centavos]), 100)",currency),
        ("Clientes únicos","SUM(Carteira[Clientes])","#,##0"),
        ("Pedidos pagos","SUM(Carteira[Pedidos])","#,##0"),
        ("Taxa de recompra","DIVIDE(SUM(Carteira[Recorrentes]), [Clientes únicos])","0.0%")])
    entregas = dataset("Logistica", delivery, [
        ("Nota média","DIVIDE(SUM(Logistica[Pontos]), SUM(Logistica[Avaliados]))","0.00"),
        ("Atrasos","SUM(Logistica[Atrasadas])","#,##0"),
        ("Taxa de atraso","DIVIDE([Atrasos], SUM(Logistica[Entregas]))","0.0%"),
        ("Pedidos avaliados","SUM(Logistica[Avaliados])","#,##0")])
    next(c for c in entregas["columns"] if c["name"]=="Faixa")["sortByColumn"]="Ordem"
    write(MODEL/"model.bim",dict(name="Olist",compatibilityLevel=1567,model=dict(culture="pt-BR",
          sourceQueryCulture="pt-BR",defaultPowerBIDataSourceVersion="powerBI_V3",tables=[carteira,entregas])))
    write(DEFINITION/"version.json",{**schema("report/definition/versionMetadata","1.0.0"),"version":"2.0.0"})
    write(DEFINITION/"report.json",{**schema("report/definition/report","2.0.0"),"themeCollection":{}})
    write(DEFINITION/"pages/pages.json",{**schema("report/definition/pagesMetadata","1.0.0"),"pageOrder":[p1,p2],"activePageName":p1})
    for page,title in [(p1,"Carteira e recompra"),(p2,"Entrega e satisfação")]:
        write(DEFINITION/"pages"/page/"page.json",{**schema("report/definition/page","2.0.0"),
              "name":page,"displayName":title,"displayOption":"FitToPage","width":1280,"height":720})
    for page,table,col,measures in [(p1,"Carteira","Recencia",["Clientes únicos","Valor pago","Taxa de recompra"]),
                                    (p2,"Logistica","Regiao",["Atrasos","Taxa de atraso","Pedidos avaliados"])]:
        for i,measure in enumerate(measures):
            visual(page,str(i),"card",measure,24+i*295,18,275,122,{"Values":[(table,measure,"Measure")]})
        visual(page,"filter","slicer",col,916,18,340,122,{"Values":[(table,col,"Column")]})
    visual(p1,"treemap","treemap","Valor pago por segmento",24,158,720,530,
           {"Group":[("Carteira","Segmento","Column")],"Values":[("Carteira","Valor pago","Measure")]})
    visual(p1,"detail","tableEx","Composição da carteira",762,158,494,530,{"Values":[
        ("Carteira","Segmento","Column"),("Carteira","Clientes únicos","Measure"),("Carteira","Valor pago","Measure")]})
    visual(p2,"reviews","clusteredBarChart","Nota média por atraso na entrega",24,158,650,530,{
        "Category":[("Logistica","Faixa","Column")],"Y":[("Logistica","Nota média","Measure")],
        "Tooltips":[("Logistica","Pedidos avaliados","Measure")]})
    visual(p2,"states","tableEx","Volume e taxa de atraso por estado",694,158,562,530,{"Values":[
        ("Logistica","UF","Column"),("Logistica","Atrasos","Measure"),("Logistica","Taxa de atraso","Measure")]})
    print(PROJECT/"Olist.pbip")


if __name__ == "__main__":
    main()
