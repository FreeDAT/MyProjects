// Power Query (Excel ou Power BI) : charge la liste des projets publiée par le pipeline,
// type les colonnes et calcule la météo avec les seuils de l'onglet « Paramètres ».
// Données > Obtenir des données > Requête vide > Éditeur avancé, puis coller ce code.
let
    Source = Csv.Document(
        Web.Contents("https://raw.githubusercontent.com/FreeDAT/MyProjects/main/pilotage-portefeuille-projets/outputs/projets.csv"),
        [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Types = Table.TransformColumnTypes(Entetes, {
        {"nom", type text}, {"ministere", type text}, {"en_cours", type logical}, {"phase", type text},
        {"cout_reference", type number}, {"cout_actuel", type number}, {"derive_cout", type number},
        {"fin_reference", type date}, {"fin_actuelle", type date}, {"glissement_mois", type number},
        {"changement_perimetre", type logical}}, "en-US"),
    EnCours = Table.SelectRows(Types, each [en_cours] = true),
    // Seuils lus dans les cellules nommées du classeur (onglet Paramètres)
    SeuilCoutOrange = Excel.CurrentWorkbook(){[Name = "SeuilCoutOrange"]}[Content]{0}[Column1],
    SeuilCoutRouge = Excel.CurrentWorkbook(){[Name = "SeuilCoutRouge"]}[Content]{0}[Column1],
    MeteoCout = Table.AddColumn(EnCours, "Météo coût", each
        if [derive_cout] = null then "gris"
        else if [derive_cout] > SeuilCoutRouge then "rouge"
        else if [derive_cout] > SeuilCoutOrange then "orange" else "vert", type text),
    Tri = Table.Sort(MeteoCout, {{"derive_cout", Order.Descending}})
in
    Tri
