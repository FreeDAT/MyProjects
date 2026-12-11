-- Nombre d'accidents et part d'accidents graves (au moins un tué ou blessé hospitalisé) par heure
WITH gravite AS (
  SELECT num_acc, MAX(CASE WHEN TRIM(grav) IN ('2', '3') THEN 1 ELSE 0 END) AS grave
  FROM usagers GROUP BY num_acc
)
SELECT CAST(SUBSTR(a.hrmn, 1, INSTR(a.hrmn, ':') - 1) AS INTEGER) AS heure,
       COUNT(*) AS accidents,
       ROUND(AVG(g.grave), 3) AS part_graves
FROM accidents a JOIN gravite g USING (num_acc)
GROUP BY heure ORDER BY heure;
