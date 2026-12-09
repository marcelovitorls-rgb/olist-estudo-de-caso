-- Abra data/olist.sqlite depois de executar pipeline.py.
-- Antes de estimar investimento de CRM, dimensione o público e o histórico de gasto.
SELECT COUNT(*) AS clientes, SUM(monetario)/100.0 AS valor_pago_historico
FROM cliente_rfm WHERE recencia > 90 AND frequencia > 1 AND m >= 4;

-- Sensibilidade ao encerramento da janela de compras entregues.
SELECT SUM(recencia > 90) AS inativos_corte_global,
       SUM(recencia - (SELECT JULIANDAY(MAX(DATE(order_purchase_timestamp))) FROM orders)
           + (SELECT JULIANDAY(MAX(compra)) FROM pedido_entregue) > 90) AS inativos_ultimo_entregue
FROM cliente_rfm;

-- O denominador da média inclui apenas pedidos com nota.
SELECT CASE WHEN atraso <= 0 THEN 'No prazo'
            WHEN atraso <= 2 THEN '1 a 2 dias' ELSE 'Mais de 2 dias' END AS faixa,
       COUNT(*) AS entregas, COUNT(nota) AS avaliados, ROUND(AVG(nota), 4) AS nota_media
FROM entrega GROUP BY 1;

-- Atraso por UF de destino. Para investigar uma rota, acrescente a origem do vendedor.
SELECT uf, COUNT(*) AS entregas, SUM(atraso > 0) AS atrasadas,
       ROUND(100.0*AVG(atraso > 0), 2) AS percentual_atraso
FROM entrega GROUP BY uf ORDER BY atrasadas DESC;
