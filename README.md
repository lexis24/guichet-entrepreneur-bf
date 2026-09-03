# Le Guichet de l'Entrepreneur — Burkina Faso

> **Votre guichet unique pour toutes vos questions sur l'entrepreneuriat au Burkina Faso**

Chatbot intelligent basé sur une architecture **RAG (Retrieval-Augmented Generation)** qui répond aux questions des entrepreneurs burkinabè sur la fiscalité, la création d'entreprise, le droit OHADA, le financement, la douane, le droit du travail et bien plus, en s'appuyant exclusivement sur une base documentaire officielle de plus de 300 documents.

---

## Table des matières

- [Le Guichet de l'Entrepreneur — Burkina Faso](#le-guichet-de-lentrepreneur--burkina-faso)
  - [Table des matières](#table-des-matières)
  - [Fonctionnalités](#fonctionnalités)
  - [Architecture](#architecture)
    - [Pipeline RAG en détail](#pipeline-rag-en-détail)
  - [Thématiques couvertes](#thématiques-couvertes)
  - [Stack technique](#stack-technique)
  - [Installation](#installation)
    - [Prérequis](#prérequis)
    - [Cloner le dépôt](#cloner-le-dépôt)
    - [Installer les dépendances](#installer-les-dépendances)
  - [Configuration](#configuration)
    - [1. Créer le fichier `.env`](#1-créer-le-fichier-env)
    - [2. Préparer la base Neon](#2-préparer-la-base-neon)
    - [3. Configurer Google Sheets](#3-configurer-google-sheets)
    - [Dictée vocale](#dictée-vocale)
  - [Indexation des documents](#indexation-des-documents)
    - [Organisation des documents](#organisation-des-documents)
    - [Lancer l'indexation](#lancer-lindexation)
  - [Lancer l'application](#lancer-lapplication)
  - [Structure du projet](#structure-du-projet)
  - [Déploiement](#déploiement)
    - [Option 1 — Hugging Face Spaces (montage double Space)](#option-1--hugging-face-spaces-montage-double-space)
    - [Option 2 — VPS (Hetzner)](#option-2--vps-hetzner)
  - [Évaluation](#évaluation)
  - [Améliorations prévues](#améliorations-prévues)
  - [Licence](#licence)
  - [Contribution](#contribution)

---

## Fonctionnalités

| Fonctionnalité | Description |
|---|---|
| **Chat intelligent** | Réponses structurées et sourcées, générées par Claude (Anthropic) |
| **Filtrage par thématique** | 9 thématiques sélectionnables (multi-sélection possible) |
| **Questions suggérées** | Banque de questions pré-rédigées, filtrées selon la thématique choisie |
| **Reranking** | Amélioration de la pertinence des passages via Voyage AI Rerank |
| **Sources citées** | Chaque réponse liste les documents officiels réellement utilisés |
| **Notation** | Échelle de satisfaction 0–5 enregistrée pour chaque réponse |
| **Logging** | Historique complet (question, réponse, thématique, note) dans Google Sheets |
| **Export** | Téléchargement de la conversation en PDF ou Word |
| **Responsive** | Interface adaptée mobile avec sidebar rétractable |
| **Dictée vocale** | Transcription en français dans la zone de composition grâce à Groq Whisper |

---

## Architecture

```
                    ┌─────────────────────┐
   Utilisateur ──▶  │   Interface Shiny    │
                    │   (Python)           │
                    └─────────┬───────────┘
                              │ question
                              ▼
                    ┌─────────────────────┐
                    │  Voyage AI           │  1️⃣ Embedding de la question
                    │  (voyage-3)          │
                    └─────────┬───────────┘
                              │ vecteur (1024 dim)
                              ▼
                    ┌─────────────────────┐
                    │  Neon PostgreSQL     │  2️⃣ Recherche vectorielle
                    │  + pgvector (HNSW)   │     top 30 passages
                    └─────────┬───────────┘
                              │ candidats
                              ▼
                    ┌─────────────────────┐
                    │  Voyage AI Rerank    │  3️⃣ Reranking
                    │  (rerank-2)          │     top 5 passages
                    └─────────┬───────────┘
                              │ contexte final
                              ▼
                    ┌─────────────────────┐
                    │  Claude (Anthropic)  │  4️⃣ Génération de la réponse
                    │  claude-sonnet       │     structurée + sources
                    └─────────┬───────────┘
                              │
                              ▼
                    ┌─────────────────────┐
                    │  Google Sheets       │  5️⃣ Logging (async)
                    └─────────────────────┘
```

### Pipeline RAG en détail

1. **Embedding** — La question de l'utilisateur est convertie en vecteur numérique par `voyage-3` (dimension 1024).
2. **Recherche vectorielle** — pgvector compare ce vecteur aux ~9 000 chunks indexés (similarité cosinus, index HNSW) et retourne les 30 passages les plus proches, filtrés par thématique si demandé.
3. **Reranking** — `rerank-2` réévalue la pertinence réelle de chaque passage vis-à-vis de la question et ne conserve que les 5 meilleurs.
4. **Génération** — Claude reçoit les 5 passages en contexte et génère une réponse structurée, sourcée et pédagogique, avec des règles strictes de *grounding* (aucune invention).
5. **Logging** — La conversation est enregistrée de façon asynchrone dans Google Sheets pour le suivi et l'évaluation.

---

## Thématiques couvertes

| Thématique | Chunks indexés |
|---|---|
| Fiscalité et finances publiques | 2 801 |
| Statistiques, études et rapports | 2 001 |
| Comptabilité et droit des sociétés (OHADA) | 1 473 |
| Import/Export et douane | 739 |
| Marchés publics | 604 |
| Sources de financement et investissement | 452 |
| Création d'entreprise et accompagnement | 415 |
| Droit social et travail | 392 |
| Services essentiels et réseaux | 171 |
| **Total** | **~9 048 chunks** issus de **305 documents** |

---

## Stack technique

| Composant | Technologie | Rôle |
|---|---|---|
| **Frontend / Backend** | [Shiny for Python](https://shiny.posit.co/py/) | Interface web réactive |
| **LLM** | [Claude](https://www.anthropic.com/claude) via [chatlas](https://posit-dev.github.io/chatlas/) | Génération des réponses |
| **Base vectorielle** | [Neon](https://neon.tech) (PostgreSQL + [pgvector](https://github.com/pgvector/pgvector)) | Stockage et recherche des embeddings |
| **Embeddings** | [Voyage AI](https://www.voyageai.com) `voyage-3` | Vectorisation des documents et questions |
| **Reranking** | Voyage AI `rerank-2` | Affinage de la pertinence |
| **Extraction PDF** | [PyMuPDF](https://pymupdf.readthedocs.io/) | Lecture robuste des PDFs (y compris OCRisés) |
| **Logging** | [gspread](https://docs.gspread.org/) + Google Sheets API | Traçabilité des conversations |
| **Export** | [ReportLab](https://www.reportlab.com/) (PDF) · [python-docx](https://python-docx.readthedocs.io/) (Word) | Téléchargement des conversations |

---

## Installation

### Prérequis

- Python **3.11+**
- Un compte [Anthropic](https://console.anthropic.com) (clé API Claude)
- Un compte [Groq](https://console.groq.com) avec une clé API (pour la dictée vocale)
- Un compte [Voyage AI](https://dashboard.voyageai.com) (clé API embeddings + reranking)
- Un projet [Neon](https://neon.tech) avec l'extension `pgvector` activée
- Un compte de service Google avec accès à un Google Sheet (pour le logging)

### Cloner le dépôt

```bash
git clone https://github.com/VOTRE_COMPTE/guichet-entrepreneur-bf.git
cd guichet-entrepreneur-bf
```

### Installer les dépendances

```bash
python -m venv venv
# Windows
venv\Scripts\activate
# Linux / macOS
source venv/bin/activate

pip install -r requirements.txt
```

---

## Configuration

### 1. Créer le fichier `.env`

À la racine du projet, créez un fichier `.env` :

```env
ANTHROPIC_API_KEY=sk-ant-...
VOYAGE_API_KEY=pa-...
DATABASE_URL=postgresql://user:password@ep-xxxx.region.aws.neon.tech/neondb?sslmode=require
GOOGLE_SHEET_ID=identifiant_de_votre_google_sheet
GROQ_API_KEY=gsk_...
```

> **Ne jamais committer le fichier `.env`** — il est déjà listé dans le `.gitignore`.

### Dictée vocale

Le bouton microphone est intégré dans la barre de composition du chat, à côté
du bouton d'envoi. Cliquez dessus pour démarrer ou arrêter l'enregistrement.
L'audio est envoyé à Groq Whisper (`whisper-large-v3`, langue `fr`) pour la
transcription finale. Groq Whisper est l'unique moteur de transcription ; le
texte est inséré dans le champ de saisie après l'arrêt de l'enregistrement.

La dictée nécessite :

- la variable `GROQ_API_KEY` dans `.env` ;
- l'autorisation d'accès au microphone dans le navigateur ;
- un navigateur Chromium moderne compatible avec `MediaRecorder` (Chrome ou
  Edge recommandés).

En cas d'erreur d'accès au microphone ou de transcription, un message d'erreur
est affiché dans l'application. Le fichier [voice_dictation.py](voice_dictation.py)
contient toute la logique backend, JavaScript et UI ; son initialisation est
appelée depuis [app.py](app.py).

### 2. Préparer la base Neon

Dans le **SQL Editor** de Neon, exécutez :

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE documents (
    id          bigserial PRIMARY KEY,
    contenu     text NOT NULL,
    source      text,
    thematique  text,
    embedding   vector(1024)
);

CREATE INDEX ON documents USING hnsw (embedding vector_cosine_ops);
CREATE INDEX ON documents (thematique);
```

### 3. Configurer Google Sheets

1. Créez un compte de service dans [Google Cloud Console](https://console.cloud.google.com)
2. Téléchargez le fichier JSON de credentials → renommez-le `google_credentials.json`
3. Partagez votre Google Sheet avec l'email du compte de service (droits **Éditeur**)
4. Structure attendue du Sheet : `Timestamp | Thématique | Question | Réponse | Note`

---

## Indexation des documents

### Organisation des documents

Placez vos PDFs dans des sous-dossiers thématiques :

```
data/
├── fiscalite_finances_publiques/
├── droit_ohada_societes/
├── entrepreneuriat_creation/
├── finance_banque_investissement/
├── marche_publics/
├── commerce_douane_normalisation/
├── droit_social_travail/
├── statistiques_etudes_rapports/
└── services_essentiels_reseaux/
```

### Lancer l'indexation

```bash
python index_builder_neon.py
```

Le script :
- Extrait le texte de chaque PDF (PyMuPDF, tolérant aux fichiers mal formés)
- Découpe en chunks (800 mots, chevauchement 200)
- Génère les embeddings par batch via Voyage AI
- Insère dans Neon
- **Ignore les documents déjà indexés** — relancez-le après chaque ajout de documents, seuls les nouveaux seront traités

```

RÉSUMÉ FINAL

  Thématiques traitées : 9
  Documents traités    : 305
  Chunks créés         : 965
  Chunks insérés       : 965
  Temps d'exécution    : 20min 2s

```

> **PDFs scannés** : les fichiers sans texte extractible sont signalés (`⚠️ Texte vide`). Passez-les par un OCR (Adobe Acrobat Pro, Tesseract...) avant de relancer l'indexation.

---

## Lancer l'application

```bash
python -m shiny run app.py
```

L'application est accessible sur [http://127.0.0.1:8000](http://127.0.0.1:8000).

---

## Structure du projet

```
guichet-entrepreneur-bf/
├── app.py                      # Application Shiny principale (UI + serveur)
├── index_builder_neon.py       # Script d'indexation vers Neon + Voyage AI
├── questions_suggestions.py    # Banque de questions suggérées par thématique
├── voice_dictation.py          # Capture audio et transcription Groq Whisper
├── requirements.txt            # Dépendances Python
├── Dockerfile                  # Image Docker pour le déploiement
├── .env                        # Variables d'environnement (non versionné)
├── .gitignore
├── google_credentials.json     # Credentials Google (non versionné)
└── data/                       # Documents PDF sources (non versionné)
    └── <thematique>/*.pdf
```

---

## Déploiement

### Option 1 — Hugging Face Spaces (montage double Space)

Architecture à deux Spaces pour rendre l'app publique tout en gardant le code privé :

- **Space privé** : contient tout le code réel
- **Space public** : un simple *loader* qui télécharge et exécute le code du Space privé via `huggingface_hub` et un token en lecture

Secrets à configurer sur le Space : `ANTHROPIC_API_KEY`, `VOYAGE_API_KEY`, `DATABASE_URL`, `GOOGLE_SHEET_ID`, `GOOGLE_CREDENTIALS_JSON`, `HF_TOKEN`.

> **Anti-veille** : un monitoring [UptimeRobot](https://uptimerobot.com) (ping toutes les 5 min) maintient le Space actif.

### Option 2 — VPS (Hetzner)

Grâce à l'architecture Neon + Voyage AI, l'image Docker est **très légère** (aucune donnée embarquée) :

```bash
# Sur le serveur (Ubuntu 22.04)
docker build -t guichet-entrepreneur .
docker run -d -p 80:7860 --env-file .env guichet-entrepreneur
```

Un serveur **CPX22** (2 vCPU, 4 GB RAM) suffit largement car la consommation mémoire de l'app est d'environ 200–300 MB.


---

## Évaluation

Le projet inclut une démarche d'évaluation continue :

- **Notes utilisateurs** (0–5) collectées dans Google Sheets après chaque réponse
- **Évaluation automatisée** possible via [Inspect AI](https://inspect.ai-safety-institute.org.uk/) et `chatlas[eval]` avec un dataset de questions/réponses de référence et un scorer `model_graded_qa`
- Critères suivis : exactitude, pertinence, complétude, *grounding* (absence d'invention), format

---

## Améliorations prévues

- [ ] **Chunking sémantique** (par section/paragraphe plutôt que taille fixe)
- [ ] **Hybrid Search** (vectoriel + BM25) pour les termes techniques juridiques
- [ ] **Mémoire de conversation** (questions de suivi contextuelles)
- [ ] **Métadonnées enrichies** (année, type de document, autorité émettrice)
- [ ] **Questions de suivi suggérées** après chaque réponse
- [ ] **Dashboard analytics** à partir des logs Google Sheets
- [ ] **Support multilingue** (mooré, dioula)
- [ ] **Pipeline de mise à jour automatique** des documents

---

## Licence

Ce projet est distribué sous licence **MIT** — voir le fichier [LICENSE](LICENSE) pour plus de détails.

---

## Contribution

Les contributions sont les bienvenues ! Pour proposer une amélioration :

1. Forkez le dépôt
2. Créez une branche (`git checkout -b feature/ma-fonctionnalite`)
3. Committez vos changements (`git commit -m "Ajout de ma fonctionnalité"`)
4. Poussez la branche (`git push origin feature/ma-fonctionnalite`)
5. Ouvrez une Pull Request

---

<p align="center">
  Développé avec par <strong>HakiliLab</strong> pour les entrepreneurs burkinabè
</p>
