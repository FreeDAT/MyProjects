-- Part d'accidents graves selon la luminosité et l'agglomération
WITH gravite AS (
  SELECT num_acc, MAX(CASE WHEN TRIM(grav) IN ('2', '3') THEN 1 ELSE 0 END) AS grave
  FROM usagers GROUP BY num_acc
)
SELECT CASE TRIM(a.lum) WHEN '1' THEN 'Plein jour' WHEN '2' THEN 'Crépuscule ou aube'
         WHEN '3' THEN 'Nuit sans éclairage' WHEN '4' THEN 'Nuit, éclairage éteint'
         WHEN '5' THEN 'Nuit avec éclairage' ELSE 'Non renseigné' END AS luminosite,
       CASE TRIM(a.agg) WHEN '1' THEN 'Hors agglomération' WHEN '2' THEN 'En agglomération' END AS zone,
       COUNT(*) AS accidents,
       ROUND(AVG(g.grave), 3) AS part_graves
FROM accidents a JOIN gravite g USING (num_acc)
GROUP BY luminosite, zone HAVING COUNT(*) >= 30
ORDER BY part_graves DESC;
