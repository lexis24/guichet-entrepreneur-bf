import os
import glob
import time
from pathlib import Path
from dotenv import load_dotenv
from pypdf import PdfReader
import voyageai
import psycopg2
from psycopg2.extras import execute_values

load_dotenv()

# ─── Configuration ────────────────────────────────────────────────────────────
VOYAGE_API_KEY = os.environ.get("VOYAGE_API_KEY")
DATABASE_URL   = os.environ.get("DATABASE_URL")
DATA_DIR       = "data"

if not VOYAGE_API_KEY:
    raise ValueError("VOYAGE_API_KEY manquante dans le fichier .env")
if not DATABASE_URL:
    raise ValueError("DATABASE_URL manquante dans le fichier .env")

THEMATIQUES = {
    "fiscalite_finances_publiques":    "Fiscalité et finances publiques",
    "droit_ohada_societes":            "Comptabilité et droit des sociétés",
    "entrepreneuriat_creation":        "Création d'entreprise et accompagnement",
    "finance_banque_investissement":   "Sources de financement et investissement",
    "marche_publics":                  "Marchés publics",
    "commerce_douane_normalisation":   "Import/Export et douane",
    "droit_social_travail":            "Droit social et travail",
    "statistiques_etudes_rapports":    "Statistiques, études et rapports",
    "services_essentiels_reseaux":     "Services essentiels et réseaux",
}

CHUNK_SIZE    = 800
CHUNK_OVERLAP = 200
BATCH_SIZE    = 20
MODEL_EMBED   = "voyage-3"

# ─── Initialisation ───────────────────────────────────────────────────────────
vo = voyageai.Client(api_key=VOYAGE_API_KEY)

def get_conn():
    """Crée une nouvelle connexion à Neon."""
    return psycopg2.connect(DATABASE_URL)

conn = get_conn()
cur  = conn.cursor()

# ─── Fonctions utilitaires ────────────────────────────────────────────────────
def extraire_texte_pdf(path: str) -> str:
    try:
        reader = PdfReader(path, strict=False)
        texte = ""
        for page in reader.pages:
            try:
                contenu = page.extract_text()
                if contenu:
                    texte += contenu + "\n"
            except Exception:
                continue
        return texte
    except Exception as e:
        print(f"  ⚠️  Erreur lecture {Path(path).name} : {e}")
        return ""


  
  


def chunker(texte: str) -> list:
    # Supprimer les caractères nuls
    texte = texte.replace("\x00", "")
    mots   = texte.split()
    chunks = []
    i = 0
    while i < len(mots):
        chunk = " ".join(mots[i:i + CHUNK_SIZE])
        if chunk.strip():
            chunks.append(chunk)
        i += CHUNK_SIZE - CHUNK_OVERLAP
    return chunks

def inserer_batch(donnees: list):
    """Insère un batch avec reconnexion automatique si la connexion est perdue."""
    global conn, cur
    try:
        execute_values(
            cur,
            """
            INSERT INTO documents (contenu, source, thematique, embedding)
            VALUES %s
            """,
            donnees,
            template="(%s, %s, %s, %s::vector)"
        )
        conn.commit()
    except psycopg2.OperationalError:
        # ✅ Reconnexion automatique
        print("  🔄 Reconnexion à Neon...")
        conn = get_conn()
        cur  = conn.cursor()
        execute_values(
            cur,
            """
            INSERT INTO documents (contenu, source, thematique, embedding)
            VALUES %s
            """,
            donnees,
            template="(%s, %s, %s, %s::vector)"
        )
        conn.commit()

def document_deja_indexe(nom_fichier: str, thematique: str) -> bool:
    """Vérifie si un fichier a déjà été indexé dans Neon."""
    global conn, cur
    try:
        cur.execute(
            "SELECT COUNT(*) FROM documents WHERE source = %s AND thematique = %s",
            (nom_fichier, thematique)
        )
        count = cur.fetchone()[0]
        return count > 0
    except psycopg2.OperationalError:
        # ✅ Reconnexion si la connexion est perdue lors de la vérification
        print("  🔄 Reconnexion à Neon (vérification)...")
        conn = get_conn()
        cur  = conn.cursor()
        cur.execute(
            "SELECT COUNT(*) FROM documents WHERE source = %s AND thematique = %s",
            (nom_fichier, thematique)
        )
        count = cur.fetchone()[0]
        return count > 0

# ─── Indexation principale ────────────────────────────────────────────────────
def indexer():
    total_docs    = 0
    total_chunks  = 0
    total_inseres = 0
    nb_themes     = len(THEMATIQUES)
    debut         = time.time()

    print("🚀 Début de l'indexation vers Neon + Voyage AI\n")

    for i, (dossier, label) in enumerate(THEMATIQUES.items(), 1):
        chemin = os.path.join(DATA_DIR, dossier)

        if not os.path.exists(chemin):
            print(f"[{i}/{nb_themes}] ⚠️  Dossier introuvable : {chemin} — ignoré")
            continue

        pdfs = glob.glob(os.path.join(chemin, "*.pdf"))
        if not pdfs:
            print(f"[{i}/{nb_themes}] ⚠️  Aucun PDF dans : {chemin} — ignoré")
            continue

        print(f"\n[{i}/{nb_themes}] 📂 {label} ({len(pdfs)} docs)")
        total_docs += len(pdfs)

        for pdf_path in pdfs:
            nom = Path(pdf_path).name

            # ✅ Vérifier si déjà indexé
            if document_deja_indexe(nom, dossier):
                print(f"  ⏭️  Déjà indexé : {nom}")
                continue

            texte = extraire_texte_pdf(pdf_path)

            if not texte.strip():
                print(f"  ⚠️  Texte vide : {nom}")
                continue

            chunks = chunker(texte)
            total_chunks += len(chunks)

            for j in range(0, len(chunks), BATCH_SIZE):
                batch = chunks[j:j + BATCH_SIZE]

                try:
                    result     = vo.embed(batch, model=MODEL_EMBED, input_type="document") # la variable result contient les embeddings pour le batch de chunks
                    embeddings = result.embeddings # 

                    donnees = [
                        (chunk, nom, dossier, embedding)
                        for chunk, embedding in zip(batch, embeddings)
                    ]

                    inserer_batch(donnees)
                    total_inseres += len(donnees)

                    print(f"  ✅ {nom} — batch {j//BATCH_SIZE + 1} ({len(donnees)} chunks)")
                    time.sleep(5)

                except Exception as e:
                    print(f"  ❌ Erreur {nom} batch {j//BATCH_SIZE + 1} : {e}")
                    # ✅ Rollback sécurisé — ignore si connexion déjà fermée
                    try:
                        conn.rollback()
                    except Exception:
                        pass

    # ─── Résumé ───────────────────────────────────────────────────────────────
    duree = time.time() - debut
    print("\n" + "=" * 55)
    print("📊 RÉSUMÉ FINAL")
    print("=" * 55)
    print(f"  ✅ Thématiques traitées : {nb_themes}")
    print(f"  📄 Documents traités    : {total_docs}")
    print(f"  🔪 Chunks créés         : {total_chunks}")
    print(f"  ✅ Chunks insérés       : {total_inseres}")
    print(f"  ⏱️  Temps d'exécution    : {int(duree//60)}min {int(duree%60)}s")
    print("=" * 55)

    cur.close()
    conn.close()

if __name__ == "__main__":
    indexer()