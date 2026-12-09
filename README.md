# Olist | Quem reativar e onde atacar os atrasos?

**Estudo de caso de Marcelo Vitor · E-commerce brasileiro · SQL, Python e Power BI**

Um marketplace precisa decidir quais clientes priorizar em uma campanha de recompra.  
A operação também precisa escolher onde concentrar as ações de entrega para melhorar a experiência de compra.  
Este estudo usa o histórico público da Olist para dimensionar essas duas decisões. O cenário de gestão é ilustrativo.

**Explore o projeto** · [Painel interativo offline](docs/index.html) · [Projeto Power BI](powerbi/Olist.pbip) · [Consultas de decisão](sql/decisoes.sql)

## O que muda na decisão

| Pergunta | Resultado observado | Implicação |
|---|---:|---|
| Quem voltou a comprar? | 2.801 de 93.357 clientes fizeram mais de uma compra elegível, ou 3,0% | Separar compradores recorrentes antes de oferecer um incentivo à carteira inteira. |
| Quanto vale o segmento em risco? | 14.799 clientes, R$ 4.540.655,81 em pagamentos históricos, 29,4% do total | Usar o valor histórico para priorizar testes. Para estimar receita incremental, é preciso medir recompra contra um controle. |
| Quanto varia a nota após dois dias de atraso? | 4,29 no prazo, 3,51 com 1–2 dias e 1,94 com mais de 2 dias | A diferença de 2,36 pontos entre os extremos comparados orienta o acompanhamento de pedidos atrasados. |
| Onde atuar primeiro? | Nordeste teve 12,7% de atraso. Sudeste acumulou 4.048 dos 6.534 atrasos do país, ou 62,0% | Investigar o Nordeste para corrigir a taxa e o Sudeste para reduzir o maior volume absoluto. |

As compras elegíveis totalizaram **R$ 15.422.461,77** em 96.477 pedidos entregues com pagamento registrado. O indicador soma o que os clientes pagaram e pode incluir frete. Receita líquida da plataforma, margem e custo de incentivo exigiriam dados adicionais.

![Painel de carteira com treemap de participação nos pagamentos e composição dos cinco segmentos](docs/carteira.png)

## Do dado bruto ao indicador

A Olist disponibilizou nove CSVs de transações anonimizadas. O pipeline importa todos em SQLite. Pedidos, clientes, pagamentos e avaliações alimentam diretamente a análise. A execução usa a revisão `d9e49802f3e92d09ee94ab9ccc5e457f207a8959` do repositório da Olist. O manifesto registra contagem de linhas e SHA-256 de cada arquivo. [Catálogo no Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) · [Distribuição utilizada](https://github.com/olist/work-at-olist-data/tree/d9e49802f3e92d09ee94ab9ccc5e457f207a8959/datasets) · [Manifesto](resultados/manifesto.csv)

| Etapa | Achado da auditoria | Tratamento |
|---|---|---|
| Identificar o comprador | 99.441 pedidos de todos os status. Um comprador pode receber novos valores de `customer_id` em compras diferentes. | Ligar o pedido pelo `customer_id` e agrupar as compras pelo `customer_unique_id`. |
| Reconciliar pagamentos | 2.961 pedidos contêm mais de um registro de pagamento na base bruta. Um pedido entregue está sem pagamento registrado. | Somar em centavos por pedido antes dos demais cruzamentos. O pedido sem valor entra na análise de entrega quando há datas válidas e fica fora do RFM. |
| Consolidar opiniões | 547 pedidos têm múltiplas avaliações na base bruta. Dos entregues, 646 estão sem nota válida. | Selecionar a resposta válida mais recente de cada pedido. Ausências ficam fora da média. A nota ficou entre 1 e 5 em todas as respostas de origem. |
| Calcular prazo | 8 dos 96.478 pedidos entregues estão sem o par de datas necessário. A previsão costuma vir à meia-noite. | Comparar datas de calendário. Atraso positivo significa entrega depois da previsão. Excluir apenas os 8 pedidos do indicador logístico. |
| Tratar tipos e duplicatas | Há 261.831 linhas excedentes idênticas na geolocalização. Brancos e campos de texto vêm em CSV. | Preservar a camada de origem no banco com brancos normalizados para nulo. Usar a UF do cliente para evitar multiplicar pedidos por CEP. Validar datas e armazenar o valor analítico em centavos inteiros. |

O modelo verifica unicidade de pedido, cliente por compra e parcela por sequência, cardinalidade após os cruzamentos e reconciliação do valor pago com o arquivo de origem. Uma falha interrompe a geração dos resultados. [Transformações SQL](sql/modelo.sql) · [Pipeline e validações](pipeline.py)

## Segmentação RFM e risco de inatividade

A referência é **17/10/2018**, a data máxima de compra de qualquer status. Para cada cliente elegível, a recência é o número de dias desde a última compra entregue e paga, a frequência é a contagem de pedidos distintos nesse conjunto e o valor monetário é a soma paga.

As notas R, F e M variam de 1 a 5. A função SQL `PERCENT_RANK()` distribui as posições em cinco faixas e preserva pontos iguais para valores iguais. Menor recência, maior frequência e maior valor recebem mais pontos. Como 90.556 clientes fizeram uma única compra, a frequência ocupa apenas as notas 1 e 5 nesta base. Dividir empates com `NTILE(5)` classificaria clientes de frequência idêntica de maneiras diferentes.

| Segmento | Regra, na ordem de aplicação | Clientes | Valor pago |
|---|---|---:|---:|
| Campeões | R ≥ 4, F ≥ 4 e M ≥ 4 | 983 | R$ 366.574,84 |
| Leais | R ≥ 3 e F ≥ 4, após separar os campeões | 821 | R$ 203.198,45 |
| Em risco | R ≤ 2 e pelo menos um entre F ou M ≥ 4 | 14.799 | R$ 4.540.655,81 |
| Hibernando | Demais clientes com R ≤ 2 | 22.589 | R$ 1.642.364,01 |
| Em desenvolvimento | Clientes restantes | 54.165 | R$ 8.669.668,66 |

**Por que o corte de 90 dias precisa de cuidado?** A última compra entregue ocorreu em 29/08/2018, 49 dias antes do fim da base. No corte de outubro, 83.998 clientes (90,0%) superam 90 dias. Recalculando a recência em 29 de agosto, o número cai para 74.837 (80,2%). O marketplace tem compras esporádicas e a janela de observação termina. Portanto, “em risco” é uma regra de priorização de CRM. A base não contém um evento que confirme abandono definitivo.

## Entrega e satisfação

| Prazo observado | Entregas | Pedidos avaliados | Nota média |
|---|---:|---:|---:|
| No prazo ou antes | 89.936 | 89.443 | 4,29 |
| 1–2 dias depois | 1.370 | 1.356 | 3,51 |
| 3–7 dias depois | 2.302 | 2.244 | 2,23 |
| 8 dias ou mais | 2.862 | 2.781 | 1,70 |

Nos atrasos acima de dois dias, a média de **1,94** pondera as 5.025 respostas dos dois últimos grupos. O declínio acompanha o atraso e já aparece entre um e dois dias. A comparação é observacional. Diferenças de produto, vendedor, época e perfil de quem avalia também podem afetar as notas.

![Painel de entregas com média de avaliação por faixa de atraso e taxa por região de destino](docs/entrega.png)

## Recomendações para o gestor

1. **CRM — testar a reativação antes de ampliar o desconto.** O cruzamento de recência acima de 90 dias, duas ou mais compras e M ≥ 4 seleciona **1.992 clientes** com **R$ 717.989,75** em pagamentos históricos. Em uma base operacional atualizada, sortear grupos de contato e controle entre clientes elegíveis para comunicação. Comparar recompra em 30 dias, receita incremental por cliente e custo do incentivo.
2. **Logística — abrir duas frentes de investigação.** No Nordeste, 1.150 de 9.044 entregas atrasaram. No Sudeste, foram 4.048 de 66.193. Começar por SP e RJ no diagnóstico de volume, com 1.820 e 1.495 atrasos. Abrir origem do vendedor, destino, transportadora e prazo prometido antes de renegociar. Acompanhar taxa e quantidade semanal de atrasos, junto com o tempo real de entrega.
3. **Atendimento — testar aviso proativo no primeiro dia após o prazo.** Priorizar pedidos ainda em trânsito com previsão vencida. Medir contatos repetidos por pedido e nota pós-entrega contra um grupo comparável. O histórico justifica o teste e a priorização. O efeito da comunicação será medido no piloto.

## Abrir e reproduzir

- **Para apresentar:** extraia o ZIP e abra `docs/index.html` no navegador. O painel funciona offline, com treemap, filtro de recência, filtro de região e detalhamento por UF.
- **No Power BI Desktop:** abra `powerbi/Olist.pbip` mantendo as pastas irmãs. Use **Atualizar** para carregar os dados agregados incorporados ao projeto. As duas páginas incluem treemap, barras, cartões, filtros e tabelas. As medidas DAX ponderam notas e taxas pelos respectivos denominadores.
- **Para reproduzir a análise:** use Python 3.10+ com SQLite 3.25+ e a biblioteca padrão. Na raiz do projeto, execute:

```sh
python pipeline.py --baixar
python gerar_powerbi.py
```

Se os nove CSVs já estiverem disponíveis, use `python pipeline.py --raw "caminho/para/os/csv"`. A execução gera o banco `data/olist.sqlite`, os agregados em `resultados/` e o painel em `docs/index.html`. Para reproduzir os números de priorização e sensibilidade, rode [decisoes.sql](sql/decisoes.sql) no banco gerado.

- **Para publicar no GitHub Pages:** envie o conteúdo extraído a um repositório e selecione a pasta `/docs` como origem do Pages. O painel publicado precisa apenas do HTML. Os arquivos brutos e o banco gerado estão cobertos pelo `.gitignore`.

**Crédito dos dados:** Olist e colaboradores. O estudo transforma o dataset em agregados, métricas RFM e análises de entrega. Dados e agregados derivados sob [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
