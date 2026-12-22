CREATE PROPERTY GRAPH membership_graph
VERTEX TABLES (prod.subject LABEL subject, prod.category LABEL category)
EDGE TABLES (
    prod.membership SOURCE KEY (subject_id) REFERENCES prod.subject (id)
    DESTINATION KEY (category_id) REFERENCES prod.category (id) LABEL belongs_to
);
