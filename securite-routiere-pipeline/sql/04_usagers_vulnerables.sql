-- Gravité par catégorie d'usager et de véhicule : piétons, deux-roues, voitures
SELECT CASE WHEN TRIM(u.catu) = '3' THEN 'Piéton'
            WHEN TRIM(v.catv) IN ('1', '80') THEN 'Vélo'
            WHEN TRIM(v.catv) IN ('2', '30', '31', '32', '33', '34', '41', '42', '43', '50', '60') THEN 'Deux-roues motorisé ou EDP'
            WHEN TRIM(v.catv) = '7' THEN 'Voiture'
            ELSE 'Autre' END AS usager,
       COUNT(*) AS usagers,
       ROUND(AVG(CASE WHEN TRIM(u.grav) = '2' THEN 1.0 ELSE 0 END) * 1000, 1) AS tues_pour_1000,
       ROUND(AVG(CASE WHEN TRIM(u.grav) IN ('2', '3') THEN 1.0 ELSE 0 END), 3) AS part_tues_ou_hospitalises
FROM usagers u LEFT JOIN vehicules v ON v.num_acc = u.num_acc AND v.id_vehicule = u.id_vehicule
GROUP BY usager ORDER BY part_tues_ou_hospitalises DESC;
