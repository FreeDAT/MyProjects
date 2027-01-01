//! Données ouvertes françaises : un plugin RustGIS (module WebAssembly).
//!
//! Cinq commandes chargent les données publiques d'une commune, par les services officiels :
//!
//! - `commune` : contour d'une commune ou d'un arrondissement municipal (API Découpage
//!   administratif, geo.api.gouv.fr) ;
//! - `iris` : contours des IRIS (service WFS de la Géoplateforme) ;
//! - `parcelles` : parcelles du cadastre (API Carto de l'IGN, par pages de 500) ;
//! - `dvf` : mutations foncières géolocalisées d'une année (fichiers DVF d'Etalab, lus par
//!   RustGIS lui-même comme un CSV à colonnes longitude/latitude) ;
//! - `adresse` : géocodage d'une adresse (service de la Géoplateforme, sur la Base Adresse
//!   Nationale).
//!
//! Un outil de géotraitement, `prix-m2`, calcule pour chaque zone le prix au mètre carré médian
//! des ventes de logements qu'elle contient. Il ne fait aucune requête : il ne lit que les
//! couches qu'on lui donne.
//!
//! Le module ne touche ni aux fichiers ni au réseau par lui-même : il demande à RustGIS
//! (`host.fetch`, `layer.addUrl`), qui n'ouvre que des adresses publiques d'internet. Dans
//! l'application web, une réponse pas encore arrivée revient `{"pending": true}` : la commande
//! rend la main aussitôt et RustGIS la relance quand la réponse est là.

use rustgis_plugin::{Kind, Request, ToolOutput, Value, geojson, host, json};

const MANIFEST: &str = include_str!("../plugin.json");

const GEO_API: &str = "https://geo.api.gouv.fr/communes";
const WFS: &str = "https://data.geopf.fr/wfs/ows";
const API_CARTO: &str = "https://apicarto.ign.fr/api/cadastre/parcelle";
const GEOCODAGE: &str = "https://data.geopf.fr/geocodage/search";
const DVF: &str = "https://files.data.gouv.fr/geo-dvf/latest/csv";
/// 500 parcelles tiennent sous la limite ordinaire d'un document (2 Mio) ; une commande peut en
/// demander 64 pages, soit 32 000 parcelles.
const PAGE_PARCELLES: usize = 500;
/// Bornes d'un prix au m² plausible : en dehors, la ligne DVF est tenue pour une erreur de saisie
/// ou une vente qui n'est pas celle d'un logement seul (lot de plusieurs biens, dépendances).
const PRIX_M2_PLAUSIBLE: (f64, f64) = (100.0, 50_000.0);

fn handle(req: Request) -> Result<Value, String> {
    match (req.kind, req.id.as_str()) {
        (Kind::Command, "commune") => commune(&req),
        (Kind::Command, "iris") => iris(&req),
        (Kind::Command, "parcelles") => parcelles(&req),
        (Kind::Command, "dvf") => dvf(&req),
        (Kind::Command, "adresse") => adresse(&req),
        (Kind::Tool, "prix-m2") => prix_m2(&req),
        (_, autre) => Err(format!("Données ouvertes françaises n'a pas de « {autre} »")),
    }
}

rustgis_plugin::export!(handle);

// ---------------------------------------------------------------------------------------------
// Adresses des services (fonctions pures, testées)
// ---------------------------------------------------------------------------------------------

/// Encode une valeur pour une adresse web (RFC 3986 : seuls les caractères non réservés restent).
pub fn encoder(s: &str) -> String {
    let mut out = String::with_capacity(s.len() * 3);
    for b in s.bytes() {
        match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => out.push(b as char),
            _ => out.push_str(&format!("%{b:02X}")),
        }
    }
    out
}

/// Vérifie un code INSEE de commune : cinq caractères, « 2A » ou « 2B » pour la Corse.
pub fn code_insee(brut: &str) -> Result<String, String> {
    let c = brut.trim().to_ascii_uppercase();
    let ok = c.len() == 5
        && (c[..2].bytes().all(|b| b.is_ascii_digit()) || c.starts_with("2A") || c.starts_with("2B"))
        && c[2..].bytes().all(|b| b.is_ascii_digit());
    if ok { Ok(c) } else { Err(format!("« {brut} » n'est pas un code INSEE de commune (cinq caractères, comme 13055)")) }
}

/// Le département d'une commune : trois chiffres outre-mer (971…), deux sinon.
pub fn departement(code: &str) -> &str {
    if code.starts_with("97") { &code[..3] } else { &code[..2] }
}

pub fn url_commune_par_code(code: &str) -> String {
    format!(
        "{GEO_API}/{code}?type=commune-actuelle,arrondissement-municipal&format=geojson&geometry=contour&fields=nom,code,population,codeDepartement"
    )
}

pub fn url_commune_par_nom(nom: &str) -> String {
    format!(
        "{GEO_API}?nom={}&boost=population&limit=1&format=geojson&geometry=contour&fields=nom,code,population,codeDepartement",
        encoder(nom)
    )
}

pub fn url_iris(code: &str) -> String {
    let filtre = encoder(&format!("code_insee='{code}'"));
    format!(
        "{WFS}?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=STATISTICALUNITS.IRIS:contours_iris&OUTPUTFORMAT=application/json&SRSNAME=CRS:84&CQL_FILTER={filtre}"
    )
}

/// Paris, Lyon et Marseille : le cadastre range un arrondissement sous le code de la commune et
/// le numéro d'arrondissement (13201 → commune 13055, arrondissement 201).
pub fn commune_et_arrondissement(code: &str) -> (&str, Option<&str>) {
    let parent = match &code[..3] {
        "132" if ("13201".."13217").contains(&code) => Some("13055"),
        "693" if ("69381".."69390").contains(&code) => Some("69123"),
        "751" if ("75101".."75121").contains(&code) => Some("75056"),
        _ => None,
    };
    match parent {
        Some(p) => (p, Some(&code[2..])),
        None => (code, None),
    }
}

pub fn url_parcelles(code: &str, section: Option<&str>, debut: usize) -> String {
    let (commune, arrondissement) = commune_et_arrondissement(code);
    let mut u = format!("{API_CARTO}?code_insee={commune}&_limit={PAGE_PARCELLES}&_start={debut}");
    if let Some(a) = arrondissement {
        u.push_str(&format!("&code_arr={a}"));
    }
    if let Some(s) = section.map(str::trim).filter(|s| !s.is_empty()) {
        u.push_str(&format!("&section={}", encoder(&s.to_ascii_uppercase())));
    }
    u
}

pub fn url_dvf(code: &str, annee: i64) -> String {
    format!("{DVF}/{annee}/communes/{}/{code}.csv", departement(code))
}

pub fn url_adresse(q: &str, limite: i64) -> String {
    format!("{GEOCODAGE}?q={}&limit={limite}", encoder(q.trim()))
}

// ---------------------------------------------------------------------------------------------
// Commandes
// ---------------------------------------------------------------------------------------------

/// Une réponse de `host.fetch` : le document JSON, ou « pas encore là » (application web).
enum Reponse {
    Prete(Value),
    EnAttente,
}

fn recuperer(url: &str) -> Result<Reponse, String> {
    let r = host::call("host.fetch", json!({"url": url, "maxBytes": 8 * 1024 * 1024}))?;
    if r.get("pending").is_some() {
        return Ok(Reponse::EnAttente);
    }
    r.get("json").cloned().map(Reponse::Prete).ok_or_else(|| format!("{url} : la réponse n'est pas du JSON"))
}

fn attente() -> Result<Value, String> {
    Ok(json!({"pending": true}))
}

/// Ajoute la couche, zoome dessus et le dit dans la barre d'état.
fn ajouter(req: &Request, nom: &str, collection: Value) -> Result<Value, String> {
    let n = collection["features"].as_array().map_or(0, Vec::len);
    if n == 0 {
        return Err(format!("{nom} : le service n'a rien renvoyé"));
    }
    host::add_layer(nom, collection)?;
    let _ = host::run("layer.zoomTo", json!({"layer": nom}));
    host::notify(&req.tr(MANIFEST, "{n} entités ajoutées : {nom}", &[("n", &n.to_string()), ("nom", nom)]));
    Ok(json!({"layer": nom, "features": n}))
}

fn code_requis(req: &Request) -> Result<String, String> {
    code_insee(req.str("code").unwrap_or_default())
}

fn commune(req: &Request) -> Result<Value, String> {
    let code = req.str("code").map(str::trim).filter(|c| !c.is_empty());
    let nom = req.str("nom").map(str::trim).filter(|n| !n.is_empty());
    let url = match (code, nom) {
        (Some(c), _) => url_commune_par_code(&code_insee(c)?),
        (None, Some(n)) => url_commune_par_nom(n),
        (None, None) => return Err("donnez un code INSEE ou un nom de commune".into()),
    };
    let Reponse::Prete(doc) = recuperer(&url)? else { return attente() };
    // Par code, l'API rend une entité ; par nom, une collection.
    let entites: Vec<Value> = match doc.get("features").and_then(Value::as_array) {
        Some(f) => f.iter().take(1).cloned().collect(),
        None if doc.get("geometry").is_some() => vec![doc],
        None => vec![],
    };
    let Some(f) = entites.first() else { return Err("aucune commune trouvée".into()) };
    let nom_couche = format!("Commune {}", f["properties"]["code"].as_str().unwrap_or("?"));
    ajouter(req, &nom_couche, geojson::collection(entites))
}

fn iris(req: &Request) -> Result<Value, String> {
    let code = code_requis(req)?;
    let Reponse::Prete(mut doc) = recuperer(&url_iris(&code))? else { return attente() };
    if let Some(f) = doc.get_mut("features").and_then(Value::as_array_mut) {
        for e in f.iter_mut() {
            corriger_axes(&mut e["geometry"]);
        }
    }
    let entites = doc["features"].as_array().cloned().unwrap_or_default();
    ajouter(req, &format!("IRIS {code}"), geojson::collection(entites))
}

/// Le contenu du tableau `features` d'une FeatureCollection écrite en JSON, et le nombre de ses
/// éléments, lus sans construire l'arbre JSON : une page de 500 parcelles analysée dans le module
/// coûterait des centaines de millions d'instructions, au-delà du budget d'un plugin. On suit
/// seulement les crochets, les accolades et les chaînes (avec leurs échappements).
pub fn tableau_entites(texte: &str) -> Option<(&str, usize)> {
    let cle = texte.find("\"features\"")?;
    let debut = cle + texte[cle..].find('[')? + 1;
    let (mut profondeur, mut dans_chaine, mut echappe, mut n, mut vide) = (0i32, false, false, 0usize, true);
    for (i, c) in texte[debut..].char_indices() {
        if dans_chaine {
            match (echappe, c) {
                (true, _) => echappe = false,
                (false, '\\') => echappe = true,
                (false, '"') => dans_chaine = false,
                _ => {}
            }
            continue;
        }
        match c {
            '"' => dans_chaine = true,
            '{' | '[' => {
                if profondeur == 0 && vide {
                    vide = false;
                    n = 1;
                }
                profondeur += 1;
            }
            '}' => profondeur -= 1,
            ']' if profondeur == 0 => return Some((&texte[debut..debut + i], n)),
            ']' => profondeur -= 1,
            ',' if profondeur == 0 => n += 1,
            _ => {}
        }
    }
    None
}

fn parcelles(req: &Request) -> Result<Value, String> {
    let code = code_requis(req)?;
    let section = req.str("section");
    let pages = req.f64("pages").unwrap_or(20.0).clamp(1.0, 60.0) as usize;
    let (mut morceaux, mut total, mut complet) = (Vec::new(), 0usize, false);
    for page in 0..pages {
        let url = url_parcelles(&code, section, page * PAGE_PARCELLES);
        let r = host::call("host.fetch", json!({"url": url, "json": false}))?;
        if r.get("pending").is_some() {
            return attente();
        }
        let texte = r["text"].as_str().ok_or_else(|| format!("{url} : pas de texte"))?;
        let (contenu, n) = tableau_entites(texte).ok_or_else(|| format!("{url} : pas une collection GeoJSON"))?;
        if n > 0 {
            morceaux.push(contenu.trim().to_string());
        }
        total += n;
        if n < PAGE_PARCELLES {
            complet = true;
            break;
        }
    }
    if total == 0 {
        return Err(format!("Parcelles {code} : le service n'a rien renvoyé"));
    }
    let suffixe =
        section.map(str::trim).filter(|s| !s.is_empty()).map(|s| format!(" section {}", s.to_ascii_uppercase())).unwrap_or_default();
    let nom = format!("Parcelles {code}{suffixe}");
    let texte = format!("{{\"type\":\"FeatureCollection\",\"features\":[{}]}}", morceaux.join(","));
    // RustGIS lit le GeoJSON lui-même, hors du budget du module.
    host::run("layer.addDataText", json!({"fileName": "parcelles.geojson", "text": texte, "name": nom}))?;
    let _ = host::run("layer.zoomTo", json!({"layer": nom}));
    host::notify(&req.tr(MANIFEST, "{n} entités ajoutées : {nom}", &[("n", &total.to_string()), ("nom", &nom)]));
    if !complet {
        host::notify(&format!("Parcelles {code} : limite de {pages} pages atteinte, la commune en a davantage (augmentez « pages »)"));
    }
    Ok(json!({"layer": nom, "features": total, "complet": complet}))
}

fn dvf(req: &Request) -> Result<Value, String> {
    let code = code_requis(req)?;
    let annee = req.f64("annee").unwrap_or(2023.0) as i64;
    if !(2014..=2030).contains(&annee) {
        return Err(format!("année {annee} hors des millésimes DVF"));
    }
    let nom = format!("DVF {code} {annee}");
    // RustGIS lit le CSV lui-même (hors du module) : pas de limite de taille ni d'analyse ici.
    let r = host::run("layer.addUrl", json!({"url": url_dvf(&code, annee), "name": nom, "zoom": true}))?;
    if r.get("pending").is_some() {
        return attente();
    }
    Ok(json!({"layer": nom, "result": r}))
}

fn adresse(req: &Request) -> Result<Value, String> {
    let q = req.str("q").map(str::trim).filter(|q| q.len() >= 3).ok_or("donnez une adresse d'au moins trois caractères")?;
    let limite = req.f64("limite").unwrap_or(5.0).clamp(1.0, 20.0) as i64;
    let Reponse::Prete(doc) = recuperer(&url_adresse(q, limite))? else { return attente() };
    let entites = doc["features"].as_array().cloned().unwrap_or_default();
    ajouter(req, &format!("Adresses : {q}"), geojson::collection(entites))
}

/// Remet en longitude/latitude une géométrie servie en latitude/longitude, ce que certains
/// services WFS font pour EPSG:4326. Le test ne vaut que pour la France métropolitaine :
/// une latitude y est entre 41 et 52, une longitude entre -6 et 10.
pub fn corriger_axes(geometrie: &mut Value) {
    let pts = geojson::positions(geometrie);
    let inverse = !pts.is_empty() && pts.iter().all(|p| (41.0..=52.0).contains(&p[0]) && (-6.0..=10.0).contains(&p[1]));
    if inverse {
        echanger(&mut geometrie["coordinates"]);
    }
}

fn echanger(v: &mut Value) {
    if let Some(a) = v.as_array_mut() {
        if a.len() >= 2 && a[0].is_number() && a[1].is_number() {
            a.swap(0, 1);
        } else {
            a.iter_mut().for_each(echanger);
        }
    }
}

// ---------------------------------------------------------------------------------------------
// Outil : prix au m² par zone
// ---------------------------------------------------------------------------------------------

/// Un nombre, qu'il soit écrit comme nombre ou comme texte (« 185000.0 », « 185000,5 »).
pub fn nombre(v: &Value) -> Option<f64> {
    v.as_f64().or_else(|| v.as_str().and_then(|s| s.trim().replace(',', ".").parse().ok())).filter(|x: &f64| x.is_finite())
}

/// Une vente retenue : un point et son prix au m².
#[derive(Debug, Clone, PartialEq)]
pub struct Vente {
    pub x: f64,
    pub y: f64,
    pub prix_m2: f64,
}

/// Regroupe les lignes DVF par mutation et ne garde que les ventes de logements mesurables.
///
/// Une mutation DVF a une ligne par lot ou par local, et la valeur foncière, celle de toute la
/// mutation, est répétée sur chaque ligne. On la compte donc une fois, rapportée à la somme des
/// surfaces bâties des maisons et appartements de la mutation. Une mutation qui comprend aussi
/// un local d'activité est écartée : son prix ne peut pas être réparti. Seules les « Vente »
/// comptent (pas les adjudications, échanges ni ventes en l'état futur d'achèvement).
pub fn ventes(entites: &[Value]) -> Vec<Vente> {
    use std::collections::BTreeMap;
    struct Mutation {
        x: f64,
        y: f64,
        prix: Option<f64>,
        surface: f64,
        ecartee: bool,
    }
    let mut mutations: BTreeMap<String, Mutation> = BTreeMap::new();
    for (i, f) in entites.iter().enumerate() {
        let p = &f["properties"];
        let Some([x, y]) = geojson::positions(&f["geometry"]).first().copied() else { continue };
        let cle = p["id_mutation"].as_str().map(str::to_string).unwrap_or_else(|| format!("ligne-{i}"));
        let m = mutations.entry(cle).or_insert(Mutation { x, y, prix: None, surface: 0.0, ecartee: false });
        if m.prix.is_none() {
            m.prix = nombre(&p["valeur_fonciere"]);
        }
        if p["nature_mutation"].as_str().is_some_and(|n| n != "Vente") {
            m.ecartee = true;
        }
        match p["type_local"].as_str() {
            Some("Maison") | Some("Appartement") => m.surface += nombre(&p["surface_reelle_bati"]).unwrap_or(0.0),
            Some(t) if t.starts_with("Local") => m.ecartee = true,
            _ => {}
        }
    }
    mutations
        .into_values()
        .filter(|m| !m.ecartee && m.surface > 0.0)
        .filter_map(|m| {
            let prix_m2 = m.prix? / m.surface;
            (PRIX_M2_PLAUSIBLE.0..=PRIX_M2_PLAUSIBLE.1).contains(&prix_m2).then_some(Vente { x: m.x, y: m.y, prix_m2 })
        })
        .collect()
}

/// Les anneaux de chaque polygone d'une géométrie Polygon ou MultiPolygon.
fn polygones(g: &Value) -> Vec<Vec<Vec<[f64; 2]>>> {
    let anneau = |r: &Value| -> Vec<[f64; 2]> {
        r.as_array().map(|pts| pts.iter().filter_map(|p| Some([p[0].as_f64()?, p[1].as_f64()?])).collect()).unwrap_or_default()
    };
    let poly = |p: &Value| -> Vec<Vec<[f64; 2]>> { p.as_array().map(|rs| rs.iter().map(anneau).collect()).unwrap_or_default() };
    match g["type"].as_str() {
        Some("Polygon") => vec![poly(&g["coordinates"])],
        Some("MultiPolygon") => g["coordinates"].as_array().map(|ps| ps.iter().map(poly).collect()).unwrap_or_default(),
        _ => vec![],
    }
}

/// Le point est-il dans l'anneau (règle pair-impair) ?
fn dans_anneau(x: f64, y: f64, r: &[[f64; 2]]) -> bool {
    let mut dedans = false;
    let n = r.len();
    let mut j = n.wrapping_sub(1);
    for i in 0..n {
        let ([xi, yi], [xj, yj]) = (r[i], r[j]);
        if (yi > y) != (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi {
            dedans = !dedans;
        }
        j = i;
    }
    dedans
}

/// Le point est-il dans la géométrie (extérieur de l'un des polygones, hors de ses trous) ?
pub fn contient(g: &Value, x: f64, y: f64) -> bool {
    polygones(g)
        .iter()
        .any(|p| p.first().is_some_and(|ext| dans_anneau(x, y, ext)) && !p.iter().skip(1).any(|trou| dans_anneau(x, y, trou)))
}

/// Quantile par interpolation linéaire (type 7 de Hyndman et Fan, celui de R et NumPy).
pub fn quantile(tries: &[f64], q: f64) -> Option<f64> {
    if tries.is_empty() {
        return None;
    }
    let h = (tries.len() - 1) as f64 * q;
    let (b, f) = (h.floor() as usize, h - h.floor());
    Some(tries[b] + f * (tries.get(b + 1).copied().unwrap_or(tries[b]) - tries[b]))
}

fn prix_m2(req: &Request) -> Result<Value, String> {
    let zones = req.features("zones")?;
    let retenues = ventes(req.features("ventes")?);
    let minimum = req.f64("minimum").unwrap_or(5.0).max(1.0) as usize;
    let cadres: Vec<Option<[f64; 4]>> = zones.iter().map(|z| geojson::bbox(&geojson::positions(&z["geometry"]))).collect();
    let mut sortie = Vec::with_capacity(zones.len());
    for (z, cadre) in zones.iter().zip(&cadres) {
        let mut prix: Vec<f64> = match cadre {
            Some([x0, y0, x1, y1]) => retenues
                .iter()
                .filter(|v| v.x >= *x0 && v.x <= *x1 && v.y >= *y0 && v.y <= *y1 && contient(&z["geometry"], v.x, v.y))
                .map(|v| v.prix_m2)
                .collect(),
            None => vec![],
        };
        prix.sort_by(f64::total_cmp);
        let publie = prix.len() >= minimum;
        let mut props = z["properties"].as_object().cloned().unwrap_or_default();
        props.remove("row");
        props.insert("ventes".into(), json!(prix.len()));
        for (cle, q) in [("prix_m2_q1", 0.25), ("prix_m2_median", 0.5), ("prix_m2_q3", 0.75)] {
            props.insert(cle.into(), if publie { json!(quantile(&prix, q).map(f64::round)) } else { Value::Null });
        }
        sortie.push(geojson::feature(z["geometry"].clone(), Value::Object(props)));
    }
    let nom = format!("{} prix au m²", req.str("zones").unwrap_or("Zones"));
    let message = req.tr(
        MANIFEST,
        "{n} zones, {ventes} ventes retenues",
        &[("n", &zones.len().to_string()), ("ventes", &retenues.len().to_string())],
    );
    Ok(ToolOutput::new().layer(&nom, geojson::collection(sortie)).message(message).into())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn carre(x0: f64, y0: f64, c: f64) -> Value {
        json!({"type": "Polygon", "coordinates": [[[x0, y0], [x0 + c, y0], [x0 + c, y0 + c], [x0, y0 + c], [x0, y0]]]})
    }

    fn ligne(id: &str, x: f64, y: f64, valeur: &str, type_local: &str, surface: Value) -> Value {
        geojson::feature(
            geojson::point(x, y),
            json!({"id_mutation": id, "nature_mutation": "Vente", "valeur_fonciere": valeur, "type_local": type_local, "surface_reelle_bati": surface}),
        )
    }

    #[test]
    fn adresses_des_services() {
        assert_eq!(encoder("12 rue d'Aix, Marseille"), "12%20rue%20d%27Aix%2C%20Marseille");
        assert_eq!(url_dvf("13201", 2023), "https://files.data.gouv.fr/geo-dvf/latest/csv/2023/communes/13/13201.csv");
        assert_eq!(url_dvf("97411", 2022), "https://files.data.gouv.fr/geo-dvf/latest/csv/2022/communes/974/97411.csv");
        assert!(url_parcelles("13201", Some("ab"), 2000).ends_with("code_insee=13055&_limit=500&_start=2000&code_arr=201&section=AB"));
        assert!(url_parcelles("84007", None, 0).ends_with("code_insee=84007&_limit=500&_start=0"));
        assert_eq!(commune_et_arrondissement("75116"), ("75056", Some("116")));
        assert_eq!(commune_et_arrondissement("69385"), ("69123", Some("385")));
        assert_eq!(commune_et_arrondissement("13055"), ("13055", None));
        assert!(url_iris("13201").ends_with("CQL_FILTER=code_insee%3D%2713201%27"));
        assert!(url_commune_par_code("13201").contains("arrondissement-municipal"));
    }

    #[test]
    fn tableau_lu_sans_analyse() {
        let t = r#"{"type":"FeatureCollection","features":[{"type":"Feature","properties":{"n":"a,]}\"b"},"geometry":{"type":"Point","coordinates":[1,2]}},{"type":"Feature","properties":{},"geometry":null}],"totalFeatures":2}"#;
        let (contenu, n) = tableau_entites(t).unwrap();
        assert_eq!(n, 2);
        let v: Value = rustgis_plugin::serde_json::from_str(&format!("[{contenu}]")).unwrap();
        assert_eq!(v[0]["properties"]["n"], "a,]}\"b");
        assert_eq!(tableau_entites(r#"{"features": [ ]}"#), Some((" ", 0)));
        assert_eq!(tableau_entites(r#"{"type":"x"}"#), None);
    }

    #[test]
    fn codes_insee() {
        assert_eq!(code_insee(" 13055 ").unwrap(), "13055");
        assert_eq!(code_insee("2a004").unwrap(), "2A004");
        assert!(code_insee("1305").is_err() && code_insee("AB123").is_err() && code_insee("13O55").is_err());
        assert_eq!(departement("97411"), "974");
        assert_eq!(departement("2A004"), "2A");
    }

    #[test]
    fn point_dans_polygone_avec_trou() {
        let g = json!({"type": "Polygon", "coordinates": [
            [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0], [0.0, 0.0]],
            [[4.0, 4.0], [6.0, 4.0], [6.0, 6.0], [4.0, 6.0], [4.0, 4.0]]
        ]});
        assert!(contient(&g, 1.0, 1.0));
        assert!(!contient(&g, 5.0, 5.0));
        assert!(!contient(&g, 11.0, 5.0));
        let m = json!({"type": "MultiPolygon", "coordinates": [carre(0.0, 0.0, 1.0)["coordinates"], carre(5.0, 5.0, 1.0)["coordinates"]]});
        assert!(contient(&m, 5.5, 5.5) && !contient(&m, 3.0, 3.0));
    }

    #[test]
    fn une_mutation_comptee_une_fois() {
        let lignes = vec![
            // Un appartement et sa cave : la valeur foncière répétée, comptée une fois.
            ligne("M1", 5.37, 43.29, "300000.0", "Appartement", json!(60)),
            ligne("M1", 5.37, 43.29, "300000.0", "Dépendance", Value::Null),
            // Une maison de 100 m² vendue 400 000 € (nombre écrit avec une virgule).
            ligne("M2", 5.38, 43.30, "400000,0", "Maison", json!("100")),
            // Un appartement avec un local commercial : écarté.
            ligne("M3", 5.38, 43.30, "500000.0", "Appartement", json!(50)),
            ligne("M3", 5.38, 43.30, "500000.0", "Local industriel. commercial ou assimilé", json!(80)),
            // Un prix aberrant (1 € le m²) : écarté.
            ligne("M4", 5.38, 43.30, "70.0", "Appartement", json!(70)),
        ];
        let v = ventes(&lignes);
        assert_eq!(v.iter().map(|v| v.prix_m2).collect::<Vec<_>>(), vec![5000.0, 4000.0]);
    }

    #[test]
    fn quantiles_comme_numpy() {
        let t = [1.0, 2.0, 3.0, 4.0];
        assert_eq!(quantile(&t, 0.5), Some(2.5));
        assert_eq!(quantile(&t, 0.25), Some(1.75));
        assert_eq!(quantile(&[], 0.5), None);
    }

    #[test]
    fn axes_inverses_corriges() {
        let mut g = json!({"type": "Polygon", "coordinates": [[[43.29, 5.37], [43.30, 5.37], [43.30, 5.38], [43.29, 5.37]]]});
        corriger_axes(&mut g);
        assert_eq!(g["coordinates"][0][0], json!([5.37, 43.29]));
        let mut bon = json!({"type": "Point", "coordinates": [5.37, 43.29]});
        corriger_axes(&mut bon);
        assert_eq!(bon["coordinates"], json!([5.37, 43.29]));
    }
}
