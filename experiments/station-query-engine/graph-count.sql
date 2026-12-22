WITH matches AS (
    SELECT * FROM GRAPH_TABLE (membership_graph
        MATCH (s:subject)-[m:belongs_to]->(c:category)
        COLUMNS (s.id AS subject_id, c.id AS category_id))
)
SELECT c.id, count(DISTINCT m.subject_id)
FROM prod.category c
LEFT JOIN matches m ON c.id = m.category_id
GROUP BY c.id ORDER BY c.id;
