# Rapports de caisse hebdomadaires

Ce modèle enregistre les recettes et dépenses puis répartit le solde à la clôture de chaque semaine. Il nécessite Python 3.12 ou plus récent et uv.

## Préparer une nouvelle installation

1. Lancez `uv run --frozen pytest -q` avec la configuration fournie. Les tests historiques utilisent le CDF et huit catégories.
2. Personnalisez `config.json` avant de créer la base.
3. Depuis la racine du projet, lancez `uv run python -c "from app.database.connection import initialize_database; initialize_database()"`. Cette commande prépare le schéma SQLite et les catégories dans `data/malekesa.db`.

| Champ | Utilisation |
| --- | --- |
| `business_name` | Nom affiché dans les rapports et leur historique. |
| `currency` | `CDF` pour des francs entiers ou `USD` pour des centimes. Aucune conversion automatique. |
| `categories` | Chaque catégorie a un `name` unique, une `description` facultative et un poids entier positif `percentage_basis_points`. Le total doit atteindre 10 000. Par exemple, 2 500 représente 25 %. |
| `boss_phone` | Numéro réservé à une intégration de messagerie. Aucun envoi automatique. Laissez ce champ vide dans les copies publiques et gardez le numéro réel privé. |

Les paramètres sont lus au démarrage. Utilisez une base distincte par entreprise. Pour changer la devise ou les catégories après initialisation, sauvegardez la base et préparez une migration ou une nouvelle base. Relancer la commande ne migre pas les données existantes.

## Consulter une période

Remplacez `1` par l’identifiant d’une période existante.

```python
from app.caisse.reports import get_financial_report, get_allocation_report

print(get_financial_report(1))
print(get_allocation_report(1))
```

La répartition est enregistrée à la clôture. Les rapports conservent la devise de chaque période.
