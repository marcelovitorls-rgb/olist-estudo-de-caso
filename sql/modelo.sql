-- Chaves e granularidade. Uma compra pode ter vários meios de pagamento.
CREATE UNIQUE INDEX pk_orders ON orders(order_id);
CREATE UNIQUE INDEX pk_customers ON customers(customer_id);
CREATE UNIQUE INDEX pk_payments ON order_payments(order_id, payment_sequential);

CREATE TABLE pagamento_pedido AS
SELECT order_id, SUM(centavos(payment_value)) AS pago_centavos
FROM order_payments GROUP BY order_id;
CREATE UNIQUE INDEX pk_pago ON pagamento_pedido(order_id);

-- Apenas respostas com nota válida; o desempate mantém um resultado estável.
CREATE TABLE ultima_avaliacao AS
WITH ranked AS (
  SELECT order_id, CAST(review_score AS INTEGER) AS nota,
         ROW_NUMBER() OVER (
           PARTITION BY order_id
           ORDER BY review_answer_timestamp DESC, review_creation_date DESC,
                    review_id DESC, CAST(review_score AS INTEGER) DESC
         ) AS pos
  FROM order_reviews WHERE review_score IN ('1','2','3','4','5')
)
SELECT order_id, nota FROM ranked WHERE pos = 1;
CREATE UNIQUE INDEX pk_nota ON ultima_avaliacao(order_id);

CREATE TABLE pedido_entregue AS
SELECT o.order_id, c.customer_unique_id, c.customer_state AS uf,
       DATE(o.order_purchase_timestamp) AS compra,
       CAST(JULIANDAY(DATE(o.order_delivered_customer_date))
          - JULIANDAY(DATE(o.order_estimated_delivery_date)) AS INTEGER) AS atraso,
       p.pago_centavos, a.nota
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id
LEFT JOIN pagamento_pedido p ON p.order_id = o.order_id
LEFT JOIN ultima_avaliacao a ON a.order_id = o.order_id
WHERE o.order_status = 'delivered';
CREATE UNIQUE INDEX pk_entregue ON pedido_entregue(order_id);

CREATE TABLE cliente_rfm AS
WITH perfil AS (
  SELECT customer_unique_id,
         CAST(JULIANDAY((SELECT MAX(DATE(order_purchase_timestamp)) FROM orders))
              - JULIANDAY(MAX(compra)) AS INTEGER) AS recencia,
         COUNT(*) AS frequencia, SUM(pago_centavos) AS monetario
  FROM pedido_entregue WHERE pago_centavos IS NOT NULL
  GROUP BY customer_unique_id
), pontos AS (
  SELECT *, 1 + MIN(4, CAST(5 * PERCENT_RANK() OVER (ORDER BY recencia DESC) AS INTEGER)) AS r,
            1 + MIN(4, CAST(5 * PERCENT_RANK() OVER (ORDER BY frequencia) AS INTEGER)) AS f,
            1 + MIN(4, CAST(5 * PERCENT_RANK() OVER (ORDER BY monetario) AS INTEGER)) AS m
  FROM perfil
)
SELECT *, CASE
  WHEN r >= 4 AND f >= 4 AND m >= 4 THEN 'Campeões'
  WHEN r >= 3 AND f >= 4 THEN 'Leais'
  WHEN r <= 2 AND (m >= 4 OR f >= 4) THEN 'Em risco'
  WHEN r <= 2 THEN 'Hibernando'
  ELSE 'Em desenvolvimento' END AS segmento
FROM pontos;
CREATE UNIQUE INDEX pk_cliente_rfm ON cliente_rfm(customer_unique_id);

CREATE VIEW entrega AS
SELECT *, CASE WHEN atraso <= 0 THEN 'No prazo'
               WHEN atraso <= 2 THEN '1–2 dias'
               WHEN atraso <= 7 THEN '3–7 dias'
               ELSE '8+ dias' END AS faixa
FROM pedido_entregue WHERE atraso IS NOT NULL;

