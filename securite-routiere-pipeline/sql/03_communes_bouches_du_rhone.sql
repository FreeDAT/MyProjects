-- Communes des Bouches-du-Rhône avec le plus d'accidents graves
WITH gravite AS (
  SELECT num_acc, MAX(CASE WHEN TRIM(grav) IN ('2', '3') THEN 1 ELSE 0 END) AS grave,
         SUM(CASE WHEN TRIM(grav) = '2' THEN 1 ELSE 0 END) AS tues
  FROM usagers GROUP BY num_acc
)
SELECT a.com AS code_commune, COUNT(*) AS accidents, SUM(g.grave) AS accidents_graves,
       SUM(g.tues) AS tues, ROUND(AVG(g.grave), 3) AS part_graves
FROM accidents a JOIN gravite g USING (num_acc)
WHERE TRIM(a.dep) = '13'
GROUP BY a.com ORDER BY accidents_graves DESC LIMIT 15;
