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
    - [4. Dictée vocale](#4-dictée-vocale)
    - [5. Paramètres de l'application (`config.py`)](#5-paramètres-de-lapplication-configpy)
    - [6. Variables d'environnement optionnelles](#6-variables-denvironnement-optionnelles)
  - [Indexation des documents](#indexation-des-documents)
    - [Organisation des documents](#organisation-des-documents)
    - [Lancer l'indexation](#lancer-lindexation)
  - [Lancer l'application](#lancer-lapplication)
  - [Structure du projet](#structure-du-projet)
  - [Déploiement](#déploiement)
    - [Option 1 — Hugging Face Spaces (montage double Space)](#option-1--hugging-face-spaces-montage-double-space)
    - [Option 2 — VPS (Hetzner)](#option-2--vps-hetzner)
  - [Tests](#tests)
  - [Recherche hybride (optionnelle, non activée)](#recherche-hybride-optionnelle-non-activée)
  - [Évaluation](#évaluation)
  - [Feuille de route](#feuille-de-route)
    - [Fait](#fait)
    - [En attente d'une décision](#en-attente-dune-décision)
    - [À faire](#à-faire)
  - [Licence](#licence)
  - [Contribution](#contribution)

---

## Fonctionnalités

| Fonctionnalité | Description |
|---|---|
| **Chat intelligent** | Réponses structurées et sourcées, générées par Claude (Anthropic) |
| **Mode Assistant / Coach** | Assistant répond à une question ; Coach transforme un objectif en plan d'action. Le mode se choisit dans la barre sous la zone de saisie. **Le mode Coach est en chantier : il n'apparaît que si `COACH_ENABLED=1`** (voir « Mode Coach en chantier ») |
| **Mémoire de conversation** | Les derniers échanges alimentent la recherche : « et combien faut-il de capital ? » est rattaché à la question précédente |
| **Filtrage par thématique** | 9 thématiques sélectionnables (multi-sélection possible) |
| **Questions suggérées** | Banque de questions et d'objectifs pré-rédigés, filtrés par thématique et par mode |
| **Reranking** | Voyage AI Rerank, avec un **seuil de pertinence** : sous ce seuil, l'application répond qu'elle ne dispose pas de l'information plutôt que d'improviser |
| **Diversité des sources** | Maximum 3 passages par document : un texte volumineux ne peut plus monopoliser le contexte |
| **Sources vérifiées** | Le bloc « Sources consultées » est construit **côté Python** à partir des passages réellement transmis au modèle : il ne peut être ni oublié ni inventé. L'année du document y figure quand elle est connue |
| **Interruption** | Bouton « Arrêter » pendant la génération ; la réponse partielle est conservée |
| **Copie** | Bouton discret sous chaque réponse |
| **Notation** | Échelle de satisfaction 0–5, rattachée à la ligne exacte de la dernière réponse |
| **Logging** | Une ligne par échange dans Google Sheets : date, thématiques, question, réponse, note, mode |
| **Export** | Téléchargement de la conversation en PDF ou Word (titres, listes, tableaux, citations) |
| **Dictée vocale** | Transcription en français dans la zone de composition grâce à Groq Whisper |
| **Responsive** | Interface adaptée mobile avec sidebar rétractable |
| **Anti-abus** | Longueur de question plafonnée et limite de débit par session |

---

## Architecture

```
                    ┌──────────────────────┐
   Utilisateur ──▶  │   Interface Shiny    │
                    │   (Python)           │
                    └─────────┬────────────┘
                              │ question (+ historique récent)
                              ▼
                    ┌──────────────────────┐
                    │  Voyage AI           │  1️⃣ Embedding de la question
                    │  (voyage-3)          │
                    └─────────┬────────────┘
                              │ vecteur (1024 dim)
                              ▼
                    ┌──────────────────────┐
                    │  Neon PostgreSQL     │  2️⃣ Recherche vectorielle
                    │  + pgvector (HNSW)   │     top 30 (Assistant) / 40 (Coach)
                    └─────────┬────────────┘
                              │ candidats
                              ▼
                    ┌──────────────────────┐
                    │  Voyage AI Rerank    │  3️⃣ Reranking
                    │  (rerank-2)          │     top 5 (Assistant) / 8 (Coach)
                    └─────────┬────────────┘
                              │ passages classés
                              ▼
                    ┌──────────────────────┐
                    │  Filtres qualité     │  4️⃣ Seuil de pertinence (0.50)
                    │  (Python)            │     + max 3 passages par document
                    └─────────┬────────────┘
                              │
                   ┌──────────┴───────────┐
            aucun  │                      │  au moins un passage
          passage  ▼                      ▼
    ┌──────────────────────┐   ┌──────────────────────┐
    │ Message de repli     │   │  Claude (Anthropic)  │  5️⃣ Génération
    │ AUCUN appel au       │   │  claude-opus-5       │     structurée
    │ modèle               │   └─────────┬────────────┘
    └──────────┬───────────┘             │
               │                         ▼
               │               ┌──────────────────────┐
               │               │  Bloc « Sources »    │  6️⃣ Construit en Python
               │               │  (Python)            │     à partir des passages
               │               └─────────┬────────────┘     réellement utilisés
               └─────────────┬───────────┘
                             ▼
                   ┌──────────────────────┐
                   │  Google Sheets       │  7️⃣ Logging (asynchrone,
                   └──────────────────────┘     une ligne par échange)
```

### Pipeline RAG en détail

1. **Enrichissement de la question** — Sur une question de suivi courte
   (« et combien faut-il de capital ? »), la question précédente est ajoutée
   au texte de recherche pour réancrer le vecteur. Purement lexical : aucun
   appel supplémentaire au modèle.
2. **Embedding** — La question est convertie en vecteur par `voyage-3`
   (dimension 1024).
3. **Recherche vectorielle** — pgvector compare ce vecteur aux ~9 300 chunks
   indexés (similarité cosinus, index HNSW) et retourne les 30 passages les
   plus proches — 40 en mode Coach — filtrés par thématique si demandé.
   Les connexions proviennent d'un pool thread-safe.
4. **Reranking** — `rerank-2` réévalue la pertinence réelle de chaque passage
   et conserve les 5 meilleurs — 8 en mode Coach.
5. **Filtres qualité** *(côté Python)* — Deux règles s'appliquent au contexte
   final :
   - **seuil de pertinence** : tout passage sous `RERANK_THRESHOLD` est
     écarté ;
   - **plafond par document** : au plus `MAX_CHUNKS_PER_SOURCE` passages issus
     d'un même fichier, en conservant toujours les mieux classés. Cela sert
     aussi de déduplication, deux chunks voisins d'un même PDF partageant la
     même source.
6. **Repli documentaire** — Si plus aucun passage ne franchit le seuil,
   l'application renvoie directement `MESSAGE_AUCUN_RESULTAT` **sans appeler
   le modèle** : ni réponse juridique fabriquée, ni appel facturé.
7. **Génération** — Claude reçoit les passages retenus (avec l'année du
   document quand elle est connue) et génère une réponse structurée, sourcée
   et pédagogique, avec des règles strictes de *grounding*.
8. **Sources** — Le bloc « Sources consultées » est assemblé en Python à
   partir des passages effectivement transmis, puis ajouté à la réponse.
9. **Historique** — La réponse est résumée **une seule fois** (modèle rapide,
   en tâche de fond) et ce résumé est réutilisé aux tours suivants.
10. **Logging** — L'échange est enregistré de façon asynchrone dans Google
    Sheets, une seule ligne, dont le numéro sert à rattacher la note de
    satisfaction.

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
| **Extraction PDF** | [pypdf](https://pypdf.readthedocs.io/) | Lecture des PDFs, tolérante aux fichiers mal formés |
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
2. Téléchargez le fichier JSON de credentials
3. Placez son **contenu intégral** dans la variable d'environnement
   `GOOGLE_CREDENTIALS_JSON` (l'application ne lit aucun fichier de
   credentials sur le disque — plus simple à déployer et moins exposé)
4. Partagez votre Google Sheet avec l'email du compte de service (droits **Éditeur**)
5. Structure attendue du Sheet :
   `Date | Thématiques | Question | Réponse | Note | Mode`

> Si `GOOGLE_SHEET_ID` ou `GOOGLE_CREDENTIALS_JSON` est absent, l'application
> démarre normalement : seule la journalisation est désactivée.

---

### 4. Dictée vocale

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

### 5. Paramètres de l'application (`config.py`)

Les secrets restent dans `.env` ; le comportement de l'application se règle
dans `config.py`. Les valeurs par défaut n'ont pas été choisies au hasard :

| Paramètre | Défaut | Rôle |
|---|---|---|
| `CHAT_MODEL` | `claude-opus-5` | Modèle de génération |
| `RERANK_THRESHOLD` | `0.50` | Score minimal d'un passage pour être transmis au modèle |
| `MAX_CHUNKS_PER_SOURCE` | `3` | Passages maximum issus d'un même document |
| `HISTORY_MAX_EXCHANGES` | `3` | Échanges transmis au pipeline RAG |
| `HISTORY_SUMMARY_THRESHOLD` | `300` | Longueur au-delà de laquelle une réponse est résumée |
| `STREAM_WORD_DELAY` | `0.02` | Pause entre deux mots à l'affichage (effet de frappe ; `0` pour désactiver) |
| `MAX_QUESTION_LENGTH` | `2000` | Longueur maximale d'une question |
| `RATE_LIMIT_MAX_QUESTIONS` | `30` | Questions par session et par heure |
| `RATE_LIMIT_WINDOW_SECONDS` | `3600` | Fenêtre de la limite de débit |
| `DB_POOL_MIN` / `DB_POOL_MAX` | `1` / `8` | Taille du pool de connexions Neon |

**Calibrage de `RERANK_THRESHOLD`.** Le seuil provient de mesures réelles sur
`rerank-2` (échelle [0, 1]) et non d'une estimation :

| Question | Score max | Score min (top 10) |
|---|---|---|
| Capital minimum d'une SARL | 0,848 | 0,676 |
| Comment obtenir un IFU | 0,746 | 0,699 |
| *Recette du tiramisu* (hors-sujet) | 0,477 | 0,239 |
| *Coupe du monde 2018* (hors-sujet) | 0,383 | 0,320 |

Les questions légitimes ne descendent pas sous 0,67 ; le hors-sujet plafonne à
0,48. `0.50` sépare les deux populations avec une marge confortable. Lorsque
plus aucun passage ne franchit ce seuil, l'application répond directement
`config.MESSAGE_AUCUN_RESULTAT` **sans appeler le modèle** : ni réponse
juridique fabriquée, ni appel facturé.

Les scores réels de chaque requête sont journalisés (`[RAG] scores=…`), ce qui
permet de réajuster le seuil sur des données de production.

### 6. Variables d'environnement optionnelles

| Variable | Effet si absente |
|---|---|
| `GROQ_API_KEY` | La dictée vocale est indisponible |
| `GOOGLE_SHEET_ID`, `GOOGLE_CREDENTIALS_JSON` | La journalisation est désactivée |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `NOTIF_EMAIL` | Les suggestions de documents ne déclenchent pas d'e-mail |
| `COACH_ENABLED` | Le mode Coach n'est pas proposé : seul le mode Assistant est disponible |

Seules `ANTHROPIC_API_KEY`, `VOYAGE_API_KEY` et `DATABASE_URL` sont
indispensables : leur absence produit une erreur explicite au démarrage.

### 7. Mode Coach en chantier (`COACH_ENABLED`)

Le mode Coach est fonctionnel mais **son affinage se poursuit** : il est donc
masqué par défaut. Son code reste intégralement dans le dépôt — prompts,
paramètres de retrieval élargis, sélecteur, tests — et rien n'est à
réintroduire le jour de la mise en service.

```env
# .env — en local uniquement (le fichier n'est pas versionné)
COACH_ENABLED=1
```

| `COACH_ENABLED` | Interface | `config.MODES` |
|---|---|---|
| absent, `0`, vide (déploiement) | Aucun sélecteur de mode affiché | `("assistant",)` |
| `1`, `true`, `yes`, `on` (poste de travail) | Sélecteur « Mode : … » avec les deux modes | `("assistant", "coach")` |

Deux garde-fous :

- `normaliser_mode()` n'accepte que les modes présents dans `config.MODES`.
  Une valeur `"coach"` envoyée par un onglet resté ouvert, ou forgée à la main,
  retombe silencieusement sur l'Assistant : le drapeau n'est pas qu'un
  masquage visuel.
- La suite de tests force `COACH_ENABLED=1` (dans `tests/conftest.py`) afin de
  continuer à couvrir le mode Coach, et `TestCoachDesactivable` vérifie
  l'état inverse.

Pour la mise en service : définir `COACH_ENABLED=1` dans l'environnement du
déploiement. Aucune modification de code n'est nécessaire.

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
- Extrait le texte de chaque PDF (pypdf, tolérant aux fichiers mal formés)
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
├── app.py                      # Application Shiny (UI + serveur)
├── config.py                   # Configuration centralisée (modèles, RAG, sécurité)
├── models.py                   # Fabrique du client de chat, bascule de mode
├── rag_pipeline.py             # Recherche, reranking, filtrage, contexte, sources
├── mode_selector.py            # Sélecteur Assistant / Coach (UI + JS)
├── prompts/
│   ├── assistant.py            # Prompt système du mode Assistant
│   └── coach.py                # Prompt système du mode Coach + transitions
├── questions_suggestions.py    # Banque de questions et d'objectifs suggérés
├── voice_dictation.py          # Capture audio et transcription Groq Whisper
├── exports.py                  # Génération PDF / Word (parseur Markdown)
├── notifications.py            # Notifications e-mail (SMTP)
├── about_ui.py                 # Modale « À propos » et ses formulaires
├── index_builder_neon.py       # Script d'indexation vers Neon + Voyage AI
├── migrations/
│   └── 001_recherche_hybride.sql   # Migration optionnelle, NON appliquée
├── tests/                      # Suite de tests (aucune clé d'API requise)
├── www/
│   ├── app.css                 # Feuille de style de l'application
│   ├── favicon.png             # Icône (dérivée de logo_Guichet.png)
│   └── …                       # Logos, drapeau, vidéo du tutoriel
├── requirements.txt            # Dépendances Python
├── .env                        # Variables d'environnement (non versionné)
├── .gitignore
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

Grâce à l'architecture Neon + Voyage AI, l'image Docker est **très légère** :
le corpus n'est pas embarqué, il vit dans la base et l'application l'interroge
par le réseau.

`Dockerfile`, `docker-compose.yml` et `.dockerignore` sont **versionnés dans
le dépôt** : le serveur n'a plus de copie divergente à maintenir.

```bash
# Sur le serveur, dans le dossier du dépôt
git pull
docker compose build
docker compose up -d
docker compose logs -f
```

Un serveur **CPX22** (2 vCPU, 4 GB RAM) suffit largement : la consommation
mémoire de l'application tourne autour de 200–300 MB.

**Ce que le serveur doit contenir en propre :** un fichier `.env`, jamais
versionné ni copié dans l'image. Ne pas y définir `COACH_ENABLED` — son
absence suffit à n'exposer que le mode Assistant (voir « Mode Coach en
chantier »).

**Après une mise à jour de `requirements.txt`**, forcer la reconstruction des
dépendances, que le cache de Docker conserverait sinon :

```bash
docker compose build --no-cache
docker compose up -d
```

#### Sauvegardes des conversations

Après chaque réponse, la conversation est enregistrée dans `shiny_bookmarks/`
(messages affichés, mémoire du modèle, historique de recherche). Le navigateur
en garde l'identifiant dans le `sessionStorage` de l'onglet : après une
coupure réseau, le rechargement de la page restaure la conversation ; à la
fermeture de l'onglet, l'identifiant disparaît, et la personne suivante sur un
ordinateur partagé ne retrouve rien. Aucun champ de formulaire n'est
sauvegardé. L'identifiant n'apparaît jamais dans l'adresse affichée.

Le dossier est monté en volume par `docker-compose.yml` pour survivre aux
redéploiements. Chaque session ne garde que sa sauvegarde la plus récente, et
« Nouveau chat » supprime la sienne ; restent celles des onglets abandonnés,
qu'une tâche cron supprime au bout de 7 jours. Sur téléphone, un onglet peut
rester ouvert des semaines ; au-delà, la conversation repart simplement de
zéro. Le conteneur écrit ces dossiers en tant que root : la tâche doit donc
être dans la crontab de root. Sur le serveur, `sudo crontab -e`, puis :

```
0 3 * * * find /chemin/du/depot/shiny_bookmarks -mindepth 1 -maxdepth 1 -mtime +7 -exec rm -rf {} +
```

#### Pourquoi ces trois fichiers sont ce qu'ils sont

- **`.dockerignore`** : sans lui, `COPY . .` embarquait `.env` dans une couche
  de l'image — les clés d'API devenaient lisibles par quiconque obtient
  celle-ci, alors que `env_file` les fournit déjà à l'exécution. Il écarte
  aussi `data/` (le corpus, plusieurs gigaoctets, utile seulement à
  l'indexation) et `.git/`.
- **Versions figées** dans `requirements.txt` : une construction sans
  épinglage installait les dernières versions publiées, différentes de celles
  testées. Le déploiement plantait au démarrage tandis que l'application
  fonctionnait en local.
- **Pas de `gcc` ni de `libpq-dev`** : `psycopg2-binary` fournit des roues
  précompilées (x86_64 et aarch64) et le reste est en Python pur. Ces paquets
  alourdissaient l'image sans jamais servir.
- **`healthcheck`** : `restart: always` ne relance qu'un processus mort, pas
  un serveur qui répond encore mais sert des erreurs.
- **Plafond sur les journaux** : l'application écrit sur la sortie standard ;
  sans `max-size`, les journaux Docker grossissent indéfiniment sur un serveur
  qui tourne des mois.


---

## Tests

La suite de tests ne nécessite **aucune clé d'API ni accès réseau** : Anthropic,
Voyage AI, Neon, Google Sheets et Groq sont simulés.

```bash
pip install pytest
python -m pytest tests/ -q
```

Couverture : recherche et reranking, seuil de pertinence, limite de 3 passages
par source, déduplication, construction des sources, historique et résolution
d'anaphores, modes Assistant et Coach, bascule de mode, repli sans résultat,
pannes RAG/LLM, journalisation Google Sheets, garde-fous de sécurité,
suggestions de questions, exports PDF/Word (y compris la mise en forme du mode
Coach) et dictée vocale.

## Recherche hybride (optionnelle, non activée)

La recherche est purement vectorielle. Une recherche hybride
(vectoriel + plein texte, fusion RRF) améliorerait le rappel sur les termes
exacts du corpus juridique — `IFU`, `CEFORE`, `RCCM`, « article 371 ».

Elle nécessite une migration de la base, fournie **prête à l'emploi mais non
appliquée** : [`migrations/001_recherche_hybride.sql`](migrations/001_recherche_hybride.sql).
Le script est additif (aucune réindexation, aucune suppression, réversible).
Tant qu'il n'est pas exécuté, le comportement reste strictement inchangé.

## Évaluation

Le projet inclut une démarche d'évaluation continue :

- **Notes utilisateurs** (0–5) collectées dans Google Sheets après chaque réponse
- **Évaluation automatisée** possible via [Inspect AI](https://inspect.ai-safety-institute.org.uk/) et `chatlas[eval]` avec un dataset de questions/réponses de référence et un scorer `model_graded_qa`
- Critères suivis : exactitude, pertinence, complétude, *grounding* (absence d'invention), format

---

## Feuille de route

### Fait

- **Mémoire de conversation** — l'historique récent alimente le pipeline RAG ;
  les questions de suivi (« et combien faut-il de capital ? ») sont
  correctement rattachées à la question précédente.
- **Seuil de pertinence** sur le reranking, calibré sur des mesures réelles,
  avec repli documentaire explicite quand aucun passage ne le franchit.
- **Diversité des sources** — au plus 3 passages par document, déduplication
  comprise.
- **Sources déterministes** — le bloc « Sources consultées » est construit en
  Python, pas laissé à l'appréciation du modèle.
- **Année du document** exploitée dans le contexte et à l'affichage, pour
  distinguer les versions successives d'un même texte (CGI 2021 / 2023 / 2025).
- **Tests** — suite exécutable sans clé d'API ni accès réseau.

### En attente d'une décision

- **Recherche hybride** (vectoriel + plein texte, fusion RRF) — pour les termes
  exacts du corpus juridique : `IFU`, `CEFORE`, `RCCM`, « article 371 ».
  Migration écrite et prête, **non appliquée** :
  [`migrations/001_recherche_hybride.sql`](migrations/001_recherche_hybride.sql).
  Additive, sans réindexation, entièrement réversible.
- **Métadonnées enrichies** (type d'acte, autorité émettrice, date de
  publication) — le schéma actuel se limite à `contenu · source · thematique`.
  Nécessite une évolution du schéma **et une réindexation** des 331 documents.
  L'année, elle, est déjà exploitée sans y toucher, car présente dans le nom
  des fichiers.

### À faire

- **Chunking sémantique** — par section ou article plutôt qu'à taille fixe
  (800 mots, chevauchement 200). C'est probablement le plus gros gain de
  qualité restant sur un corpus de textes de loi structurés en articles.
- **Documents OCRisés** — `data/OCR/` contient 110 documents qui ne sont pas
  encore indexés (l'indexeur ne parcourt que les 9 dossiers thématiques).
- **Questions de suivi suggérées** après chaque réponse.
- **Notation par réponse** plutôt que par session — utile pour l'évaluation
  fine ; suppose de rattacher un widget à chaque message.
- **Dashboard analytics** à partir des logs Google Sheets.
- **Support multilingue** (mooré, dioula).
- **Pipeline de mise à jour automatique** des documents.
- **`Dockerfile`** — mentionné dans la section Déploiement, reste à écrire.

---

## Licence

Ce projet est distribué sous licence **MIT**.

> Le fichier `LICENSE` n'est pas encore présent dans le dépôt : ajoutez-y le
> texte de la licence MIT au nom de HakiliLab pour rendre cette mention
> opposable.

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
