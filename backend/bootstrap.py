import getpass, re
from . import config, database, security
from .basex_identity import BaseXIdentityStore

def main():
    database.initialize()
    if config.STORAGE_BACKEND == "basex":
        store=BaseXIdentityStore()
        if any(user["role"]=="admin" for user in store.users()):
            print("Un compte administrateur existe déjà dans BaseX.")
            return
        print("Création du premier compte administrateur OliveConnect dans BaseX.")
        name=input("Nom : ").strip()
        email=input("E-mail : ").strip().lower()
        password=getpass.getpass("Mot de passe (12 caractères minimum) : ")
        confirm=getpass.getpass("Confirmer le mot de passe : ")
        if not name or not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$",email):
            raise SystemExit("Nom ou adresse e-mail invalide.")
        if len(password)<12 or password!=confirm:
            raise SystemExit("Les mots de passe ne correspondent pas ou sont trop courts.")
        digest,salt=security.password_record(password)
        store.create_user(name=name,email=email,password_hash=digest,salt=salt,role="admin")
        print("Administrateur créé dans BaseX. Démarrez l'application avec python -m backend.server.")
        return
    with database.connect() as db:
        if db.execute("SELECT 1 FROM users WHERE role='admin' LIMIT 1").fetchone():
            print("Un compte administrateur existe déjà.")
            return
    print("Création du premier compte administrateur OliveConnect.")
    name=input("Nom : ").strip()
    email=input("E-mail : ").strip().lower()
    password=getpass.getpass("Mot de passe (12 caractères minimum) : ")
    confirm=getpass.getpass("Confirmer le mot de passe : ")
    if not name or not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$",email):
        raise SystemExit("Nom ou adresse e-mail invalide.")
    if len(password)<12 or password!=confirm:
        raise SystemExit("Les mots de passe ne correspondent pas ou sont trop courts.")
    digest,salt=security.password_record(password)
    with database.connect() as db:
        db.execute("INSERT INTO users(name,email,password_hash,salt,role) VALUES(?,?,?,?,'admin')",
                   (name,email,digest,salt))
    print("Administrateur créé. Démarrez l'application avec python -m backend.server.")

if __name__=="__main__": main()
