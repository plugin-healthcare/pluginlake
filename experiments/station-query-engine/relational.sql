SELECT c.id, count(DISTINCT m.subject_id)
FROM prod.category c
LEFT JOIN prod.membership m ON c.id = m.category_id
GROUP BY c.id ORDER BY c.id;
