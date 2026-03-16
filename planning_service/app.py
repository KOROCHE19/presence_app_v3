# service planning - gere les classes, promotions et la liste des etudiants
# l'admin ajoute les etudiants ici, les formateurs peuvent juste lire

import os
import jwt
from datetime import datetime
from functools import wraps
from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy

app = Flask(__name__)

app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'postgresql://planning_user:planning_pass@localhost:5432/planning_db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'secret123')

db = SQLAlchemy(app)


# table classe (ex: BTS SIO, LP Dev Web...)
class Classe(db.Model):
    __tablename__ = 'classes'
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(20), unique=True, nullable=False)
    description = db.Column(db.Text)

    # une classe a plusieurs promotions
    promotions = db.relationship('Promotion', backref='classe', lazy=True)

    def to_dict(self):
        return {'id': self.id, 'nom': self.nom, 'code': self.code, 'description': self.description}


# table promotion (ex: BTS SIO 2025-2026, groupe A...)
class Promotion(db.Model):
    __tablename__ = 'promotions'
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(100), nullable=False)
    annee = db.Column(db.String(20), nullable=False)  # ex: 2025-2026
    classe_id = db.Column(db.Integer, db.ForeignKey('classes.id'), nullable=False)

    # une promotion a plusieurs etudiants
    etudiants = db.relationship('Etudiant', backref='promotion', lazy=True)

    def to_dict(self, avec_etudiants=False):
        d = {
            'id': self.id,
            'nom': self.nom,
            'annee': self.annee,
            'classe_id': self.classe_id,
            'classe_nom': self.classe.nom if self.classe else None,
            'nb_etudiants': len(self.etudiants)
        }
        if avec_etudiants:
            d['etudiants'] = [e.to_dict() for e in self.etudiants]
        return d


# table etudiant
class Etudiant(db.Model):
    __tablename__ = 'etudiants'
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(80), nullable=False)
    prenom = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    numero_etudiant = db.Column(db.String(20), unique=True)
    promotion_id = db.Column(db.Integer, db.ForeignKey('promotions.id'), nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'nom': self.nom,
            'prenom': self.prenom,
            'email': self.email,
            'numero_etudiant': self.numero_etudiant,
            'promotion_id': self.promotion_id,
            'is_active': self.is_active
        }


# verif token
def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        if 'Authorization' in request.headers:
            parts = request.headers['Authorization'].split(' ')
            if len(parts) == 2:
                token = parts[1]
        if not token:
            return jsonify({'error': 'token manquant'}), 401
        try:
            data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])
        except:
            return jsonify({'error': 'token invalide'}), 401
        return f(data, *args, **kwargs)
    return decorated


@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok'}), 200


# --- classes ---

@app.route('/planning/classes', methods=['GET'])
@token_required
def get_classes(user):
    classes = Classe.query.all()
    return jsonify({'classes': [c.to_dict() for c in classes]}), 200


@app.route('/planning/classes', methods=['POST'])
@token_required
def creer_classe(user):
    if user.get('role') != 'admin':
        return jsonify({'error': 'admin seulement'}), 403

    data = request.get_json()
    if not data.get('nom') or not data.get('code'):
        return jsonify({'error': 'nom et code obligatoires'}), 400

    if Classe.query.filter_by(code=data['code']).first():
        return jsonify({'error': 'code deja utilisé'}), 400

    c = Classe(nom=data['nom'], code=data['code'], description=data.get('description'))
    db.session.add(c)
    db.session.commit()

    return jsonify({'message': 'classe créée', 'classe': c.to_dict()}), 201


# --- promotions ---

@app.route('/planning/promotions', methods=['GET'])
@token_required
def get_promotions(user):
    # filtre par classe si demandé
    q = Promotion.query
    if request.args.get('classe_id'):
        q = q.filter_by(classe_id=request.args.get('classe_id', type=int))
    promotions = q.all()
    return jsonify({'promotions': [p.to_dict() for p in promotions]}), 200


@app.route('/planning/promotions/<int:id>', methods=['GET'])
@token_required
def voir_promotion(user, id):
    p = Promotion.query.get_or_404(id)
    return jsonify(p.to_dict(avec_etudiants=True)), 200


@app.route('/planning/promotions', methods=['POST'])
@token_required
def creer_promotion(user):
    if user.get('role') != 'admin':
        return jsonify({'error': 'admin seulement'}), 403

    data = request.get_json()
    if not data.get('nom') or not data.get('annee') or not data.get('classe_id'):
        return jsonify({'error': 'nom, annee et classe_id obligatoires'}), 400

    # verif que la classe existe
    if not Classe.query.get(data['classe_id']):
        return jsonify({'error': 'classe introuvable'}), 404

    p = Promotion(nom=data['nom'], annee=data['annee'], classe_id=data['classe_id'])
    db.session.add(p)
    db.session.commit()

    return jsonify({'message': 'promotion créée', 'promotion': p.to_dict()}), 201


# --- etudiants ---

@app.route('/planning/etudiants', methods=['GET'])
@token_required
def get_etudiants(user):
    q = Etudiant.query.filter_by(is_active=True)
    if request.args.get('promotion_id'):
        q = q.filter_by(promotion_id=request.args.get('promotion_id', type=int))
    etudiants = q.all()
    return jsonify({'etudiants': [e.to_dict() for e in etudiants]}), 200


@app.route('/planning/etudiants', methods=['POST'])
@token_required
def ajouter_etudiant(user):
    if user.get('role') != 'admin':
        return jsonify({'error': 'admin seulement'}), 403

    data = request.get_json()
    for champ in ['nom', 'prenom', 'email', 'promotion_id']:
        if not data.get(champ):
            return jsonify({'error': 'champ manquant : ' + champ}), 400

    if Etudiant.query.filter_by(email=data['email'].lower()).first():
        return jsonify({'error': 'email deja utilisé'}), 400

    if not Promotion.query.get(data['promotion_id']):
        return jsonify({'error': 'promotion introuvable'}), 404

    e = Etudiant(
        nom=data['nom'],
        prenom=data['prenom'],
        email=data['email'].lower(),
        numero_etudiant=data.get('numero_etudiant'),
        promotion_id=data['promotion_id']
    )
    db.session.add(e)
    db.session.commit()

    return jsonify({'message': 'etudiant ajouté', 'etudiant': e.to_dict()}), 201


# ---------------------------------------------------------------------------
# Utilitaires d'extraction multi-format
# ---------------------------------------------------------------------------

def _est_header(cols):
    """Renvoie True si la ligne ressemble à un en-tête."""
    mots_cles = {'nom', 'prenom', 'prénom', 'email', 'mail', 'numero', 'numéro', 'etudiant', 'étudiant'}
    return any(c.lower().strip() in mots_cles for c in cols if c)


def _enregistrer_etudiant(cols, numero_ligne, promotion_id, erreurs):
    """
    Tente de créer un Etudiant à partir d'une liste de colonnes.
    Retourne True si l'étudiant a été ajouté, False sinon.
    Colonnes attendues (dans l'ordre) : nom, prenom, email[, numero_etudiant]
    """
    cols = [str(c).strip().strip('"') for c in cols]

    if len(cols) < 3:
        erreurs.append(f'ligne {numero_ligne} ignorée (pas assez de colonnes)')
        return False

    nom    = cols[0]
    prenom = cols[1]
    email  = cols[2].lower()
    numero = cols[3] if len(cols) > 3 and cols[3] else None

    if not nom or not prenom or not email or '@' not in email:
        erreurs.append(f'ligne {numero_ligne} ignorée (données invalides)')
        return False

    if Etudiant.query.filter_by(email=email).first():
        erreurs.append(f'ligne {numero_ligne} ignorée (email déjà existant) : {email}')
        return False

    db.session.add(Etudiant(
        nom=nom,
        prenom=prenom,
        email=email,
        numero_etudiant=numero,
        promotion_id=promotion_id
    ))
    return True


def _extraire_csv(octets):
    """
    Parse un fichier CSV (séparateur , ou ;).
    Renvoie une liste de listes de chaînes (une par ligne, sans header).
    """
    import io
    contenu = octets.decode('utf-8', errors='ignore')
    lignes_brutes = contenu.strip().split('\n')
    lignes = []
    for i, ligne in enumerate(lignes_brutes):
        ligne = ligne.strip()
        if not ligne:
            continue
        sep = ';' if ';' in ligne else ','
        cols = [c.strip().strip('"') for c in ligne.split(sep)]
        if i == 0 and _est_header(cols):
            continue
        lignes.append(cols)
    return lignes


def _extraire_excel(octets):
    """
    Parse un fichier Excel (.xlsx / .xls).
    Lit la première feuille, ignore la première ligne si c'est un header.
    Renvoie une liste de listes de chaînes.
    """
    import io
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(octets), read_only=True, data_only=True)
    ws = wb.active
    lignes = []
    premiere = True
    for row in ws.iter_rows(values_only=True):
        cols = [str(c) if c is not None else '' for c in row]
        if premiere:
            premiere = False
            if _est_header(cols):
                continue
        if any(c.strip() for c in cols):  # ignorer les lignes vides
            lignes.append(cols)
    wb.close()
    return lignes


def _extraire_pdf(octets):
    """
    Extrait les données étudiants d'un PDF en cherchant un tableau structuré.
    Chaque ligne du tableau devient une liste de chaînes.
    Renvoie une liste de listes de chaînes.
    """
    import io
    import pdfplumber
    lignes = []
    with pdfplumber.open(io.BytesIO(octets)) as pdf:
        premiere_ligne = True
        for page in pdf.pages:
            # Tentative d'extraction de tableaux structurés
            tables = page.extract_tables()
            if tables:
                for table in tables:
                    for row in table:
                        if row is None:
                            continue
                        cols = [str(c).strip() if c else '' for c in row]
                        if premiere_ligne and _est_header(cols):
                            premiere_ligne = False
                            continue
                        premiere_ligne = False
                        if any(c for c in cols):
                            lignes.append(cols)
            else:
                # Repli : extraction ligne à ligne depuis le texte brut
                texte = page.extract_text() or ''
                for i, ligne in enumerate(texte.split('\n')):
                    ligne = ligne.strip()
                    if not ligne:
                        continue
                    sep = ';' if ';' in ligne else ','
                    cols = [c.strip() for c in ligne.split(sep)]
                    if premiere_ligne and _est_header(cols):
                        premiere_ligne = False
                        continue
                    premiere_ligne = False
                    if any(c for c in cols):
                        lignes.append(cols)
    return lignes


# ---------------------------------------------------------------------------
# Endpoint d'import multi-format
# Format attendu (toutes sources) : nom, prenom, email[, numero_etudiant]
# Formats acceptés : .csv / .txt  |  .xlsx / .xls  |  .pdf
# L'ancien chemin /import-csv est conservé comme alias pour la compatibilité.
# ---------------------------------------------------------------------------

def _traiter_import(user, promotion_id, fichier):
    """Logique partagée entre les deux routes d'import."""
    if user.get('role') != 'admin':
        return jsonify({'error': 'admin seulement'}), 403

    if not promotion_id or not Promotion.query.get(promotion_id):
        return jsonify({'error': 'promotion_id invalide'}), 400

    if not fichier or fichier.filename == '':
        return jsonify({'error': 'pas de fichier envoyé'}), 400

    nom_fichier  = fichier.filename.lower()
    octets       = fichier.read()
    erreurs      = []

    try:
        if nom_fichier.endswith(('.xlsx', '.xls')):
            lignes = _extraire_excel(octets)
            format_detecte = 'Excel'
        elif nom_fichier.endswith('.pdf'):
            lignes = _extraire_pdf(octets)
            format_detecte = 'PDF'
        else:
            # CSV par défaut (.csv, .txt ou extension inconnue)
            lignes = _extraire_csv(octets)
            format_detecte = 'CSV'
    except Exception as exc:
        return jsonify({'error': f'Impossible de lire le fichier ({format_detecte if "format_detecte" in dir() else "?"}) : {exc}'}), 400

    nb_ajoutes = 0
    nb_ignores = 0

    for i, cols in enumerate(lignes, start=1):
        if _enregistrer_etudiant(cols, i, promotion_id, erreurs):
            nb_ajoutes += 1
        else:
            nb_ignores += 1

    db.session.commit()
    return jsonify({
        'message'  : f'{nb_ajoutes} étudiant(s) importé(s) depuis {format_detecte}, {nb_ignores} ignoré(s)',
        'format'   : format_detecte,
        'nb_ajoutes': nb_ajoutes,
        'nb_ignores': nb_ignores,
        'erreurs'  : erreurs
    }), 201


@app.route('/planning/etudiants/import', methods=['POST'])
@token_required
def importer_fichier(user):
    """Import multi-format : CSV, Excel (.xlsx) ou PDF."""
    promotion_id = request.form.get('promotion_id', type=int)
    fichier      = request.files.get('fichier')
    return _traiter_import(user, promotion_id, fichier)


# Alias maintenu pour la rétrocompatibilité avec d'éventuels clients existants
@app.route('/planning/etudiants/import-csv', methods=['POST'])
@token_required
def importer_csv(user):
    """Alias vers /import (rétrocompatibilité)."""
    promotion_id = request.form.get('promotion_id', type=int)
    fichier      = request.files.get('fichier')
    return _traiter_import(user, promotion_id, fichier)


@app.route('/planning/etudiants/<int:id>', methods=['GET'])
@token_required
def voir_etudiant(user, id):
    e = Etudiant.query.get_or_404(id)
    return jsonify(e.to_dict()), 200


@app.route('/planning/etudiants/<int:id>', methods=['PUT'])
@token_required
def modifier_etudiant(user, id):
    if user.get('role') != 'admin':
        return jsonify({'error': 'admin seulement'}), 403

    e = Etudiant.query.get_or_404(id)
    data = request.get_json()

    if 'nom' in data: e.nom = data['nom']
    if 'prenom' in data: e.prenom = data['prenom']
    if 'promotion_id' in data: e.promotion_id = data['promotion_id']
    if 'is_active' in data: e.is_active = data['is_active']

    db.session.commit()
    return jsonify({'message': 'etudiant modifié', 'etudiant': e.to_dict()}), 200


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        print("tables planning créées")
    app.run(host='0.0.0.0', port=5002, debug=True)
