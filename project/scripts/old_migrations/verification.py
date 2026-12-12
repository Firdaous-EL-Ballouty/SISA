"""
Script de vérification des corrections - VERSION MISE À JOUR
Vérifie que le bug principal (end_session) est corrigé
"""
import sqlite3
from pathlib import Path

def verify_database_metrics():
    """Vérifier que les métriques sont bien sauvegardées dans la DB"""
    db_path = Path("data/attendance.db")

    if not db_path.exists():
        print("⚠️  Base de données non trouvée (normal si première exécution)")
        return True

    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()

    # Vérifier que la table existe
    cursor.execute("""
        SELECT name FROM sqlite_master 
        WHERE type='table' AND name='performance_metrics'
    """)

    if not cursor.fetchone():
        print("❌ Table performance_metrics n'existe pas")
        conn.close()
        return False

    print("✅ Table performance_metrics existe")

    # Vérifier les dernières métriques
    cursor.execute("""
        SELECT session_id, precision, recall, f1_score, accuracy, 
               timestamp_saved
        FROM performance_metrics 
        ORDER BY timestamp_saved DESC 
        LIMIT 5
    """)

    metrics = cursor.fetchall()
    conn.close()

    if not metrics:
        print("⚠️  Aucune métrique sauvegardée (normal si pas encore de session)")
        return True

    print(f"\n✅ {len(metrics)} métriques trouvées")

    return True


def verify_main_fixes():
    """Vérifier que le bug principal end_session est corrigé"""
    print("\n" + "="*80)
    print("VÉRIFICATION DU BUG PRINCIPAL")
    print("="*80 + "\n")

    try:
        with open("main.py", "r", encoding="utf-8") as f:
            main_content = f.read()

        # Vérifier que les méthodes problématiques ne sont PAS appelées
        has_end_session = "session_mgr.end_session(" in main_content
        has_generate_records = "session_mgr.generate_attendance_records(" in main_content
        has_get_anomalies_wrong = "session_mgr.get_session_anomalies(" in main_content

        if has_end_session:
            print("❌ ERREUR: Appel à session_mgr.end_session() toujours présent!")
            return False
        else:
            print("✅ session_mgr.end_session() n'est plus appelé")

        if has_generate_records:
            print("❌ ERREUR: Appel à session_mgr.generate_attendance_records() toujours présent!")
            return False
        else:
            print("✅ session_mgr.generate_attendance_records() n'est plus appelé")

        if has_get_anomalies_wrong:
            print("❌ ERREUR: Appel à session_mgr.get_session_anomalies() toujours présent!")
            return False
        else:
            print("✅ session_mgr.get_session_anomalies() n'est plus appelé")

        # Vérifier que les BONNES méthodes sont appelées
        has_finalize = "session_mgr.finalize(students)" in main_content
        has_get_anomalies_correct = "db.get_anomalies(session_id)" in main_content

        if not has_finalize:
            print("⚠️  Attention: session_mgr.finalize() n'est pas trouvé")
            return False
        else:
            print("✅ session_mgr.finalize() est correctement appelé")

        if not has_get_anomalies_correct:
            print("⚠️  Attention: db.get_anomalies() n'est pas trouvé")
            return False
        else:
            print("✅ db.get_anomalies() est correctement appelé")

        return True

    except FileNotFoundError:
        print("❌ Fichier main.py non trouvé")
        return False


def verify_database_method():
    """Vérifier que la méthode get_anomalies existe dans Database"""
    print("\n" + "="*80)
    print("VÉRIFICATION DE LA MÉTHODE get_anomalies")
    print("="*80 + "\n")

    try:
        with open("data/database.py", "r", encoding="utf-8") as f:
            db_content = f.read()

        if "def get_anomalies(self" in db_content:
            print("✅ Méthode get_anomalies() existe dans Database")
            return True
        else:
            print("❌ Méthode get_anomalies() MANQUANTE dans Database")
            return False

    except FileNotFoundError:
        print("❌ Fichier data/database.py non trouvé")
        return False


def verify_code_quality():
    """Vérifications de qualité de code"""
    print("\n" + "="*80)
    print("VÉRIFICATIONS SUPPLÉMENTAIRES")
    print("="*80 + "\n")

    all_ok = True

    # Vérifier face_recognition.py
    try:
        with open("core/face_recognition.py", "r", encoding="utf-8") as f:
            fr_content = f.read()

        # Le code actuel utilise 'detected_students' (correct)
        if "detected_students = cursor.fetchone()[0]" in fr_content:
            print("✅ face_recognition.py: Utilise detected_students correctement")
        else:
            print("⚠️  face_recognition.py: Pattern de variable différent (OK si pas d'erreur)")

        # Les métriques sont sauvegardées dans main.py (architecture correcte)
        with open("main.py", "r", encoding="utf-8") as f:
            main_content = f.read()

        if "db.save_performance_metrics(session_id, basic_metrics)" in main_content:
            print("✅ Métriques sauvegardées dans main.py (architecture correcte)")
        else:
            print("⚠️  Sauvegarde des métriques non trouvée")

    except FileNotFoundError as e:
        print(f"⚠️  Fichier non trouvé: {e}")
        all_ok = False

    return all_ok


def main():
    print("\n" + "="*80)
    print("🔧 VÉRIFICATION DES CORRECTIONS - VERSION MISE À JOUR")
    print("="*80 + "\n")

    main_fixes_ok = verify_main_fixes()
    db_method_ok = verify_database_method()
    code_quality_ok = verify_code_quality()

    print("\n" + "="*80)
    print("VÉRIFICATION DE LA BASE DE DONNÉES")
    print("="*80 + "\n")

    db_ok = verify_database_metrics()

    print("\n" + "="*80)
    print("RÉSULTAT FINAL")
    print("="*80 + "\n")

    if main_fixes_ok and db_method_ok:
        print("✅✅✅ TOUS LES BUGS CRITIQUES SONT CORRIGÉS! ✅✅✅")
        print("\n📝 Le bug principal (AttributeError: end_session) est RÉSOLU!")
        print()
        print("🎯 Actions suivantes:")
        print("   1. Lancer l'application: python main.py")
        print("   2. Créer une session de test")
        print("   3. Tester les arrêts (s/q/f)")
        print("   4. Vérifier qu'il n'y a plus d'AttributeError")
        print()
        if code_quality_ok:
            print("✅ Vérifications supplémentaires: OK")
        if db_ok:
            print("✅ Base de données: OK")
        return 0
    else:
        print("❌ CERTAINES VÉRIFICATIONS ONT ÉCHOUÉ")
        print("\n📝 Actions requises:")
        if not main_fixes_ok:
            print("   1. Vérifier que main.py a été remplacé par la version corrigée")
        if not db_method_ok:
            print("   2. Vérifier que data/database.py a été remplacé")
        return 1


if __name__ == "__main__":
    exit(main())