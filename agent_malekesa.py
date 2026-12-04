# MALEKESA AGENT - v1
# Agent de gestion pour Moulin à Riz - Village de Malekesa, Congo
# Par Ephraim Liambi
# Étape 1: Sans API (règles). Étape 2: Avec API.

from fpdf import FPDF
import datetime

semaine_data = {
    "semaine": "Semaine 49 - 2026",
    "client": "Moulin a Riz - Malekesa, Congo",
    "kg_total": 1200,
    "revenu": 500000,
    "carburant": 180000,
    "maintenance": 50000,
    "salaires": 120000,
}

depenses = semaine_data["carburant"] + semaine_data["maintenance"] + semaine_data["salaires"]
benefice = semaine_data["revenu"] - depenses
statut = "BENEFICE" if benefice >= 0 else "PERTE"
pourcent_carburant = (semaine_data["carburant"] / semaine_data["revenu"]) * 100

def analyser(data, benefice, pourcent_carburant):
    suggestions = []
    if pourcent_carburant > 40:
        suggestions.append(f"1. Carburant trop eleve ({pourcent_carburant:.1f}% du revenu). Verifiez le moteur et le fournisseur de diesel.")
    else:
        suggestions.append(f"1. Carburant sous controle ({pourcent_carburant:.1f}% du revenu). Continuez.")
    if data["maintenance"] > 80000:
        suggestions.append("2. Maintenance elevee cette semaine. Prevoyez l'entretien le dimanche pour eviter une panne en pleine semaine.")
    else:
        suggestions.append("2. Maintenance normale. Pensez a verifier l'huile et les courroies avant la grosse saison.")
    if benefice < 0:
        suggestions.append("3. Vous etes en PERTE cette semaine. Envisagez d'augmenter le prix de 50 CDF/kg ou de reduire les avances sur salaires.")
    else:
        suggestions.append("3. Semaine rentable. Mettez de cote 10% du benefice pour la prochaine maintenance.")
    return suggestions

suggestions = analyser(semaine_data, benefice, pourcent_carburant)

pdf = FPDF()
pdf.add_page()
pdf.set_font("Helvetica", "B", 18)
pdf.cell(0, 12, "MALEKESA AGENT", new_x="LMARGIN", new_y="NEXT", align="C")
pdf.set_font("Helvetica", "", 12)
pdf.cell(0, 10, "Rapport Hebdomadaire - Moulin a Riz", new_x="LMARGIN", new_y="NEXT", align="C")
pdf.cell(0, 10, f"{semaine_data['semaine']} | {semaine_data['client']}", new_x="LMARGIN", new_y="NEXT", align="C")
pdf.ln(5)
pdf.set_font("Helvetica", "B", 14)
pdf.cell(0, 10, "1. Chiffres Cles", new_x="LMARGIN", new_y="NEXT")
pdf.set_font("Helvetica", "", 12)
pdf.cell(0, 8, f"Riz traite : {semaine_data['kg_total']} kg", new_x="LMARGIN", new_y="NEXT")
pdf.cell(0, 8, f"Revenu total : {semaine_data['revenu']} CDF", new_x="LMARGIN", new_y="NEXT")
pdf.cell(0, 8, f"Depenses totales : {depenses} CDF", new_x="LMARGIN", new_y="NEXT")
pdf.cell(0, 8, f"  - Carburant : {semaine_data['carburant']} CDF", new_x="LMARGIN", new_y="NEXT")
pdf.cell(0, 8, f"  - Maintenance : {semaine_data['maintenance']} CDF", new_x="LMARGIN", new_y="NEXT")
pdf.cell(0, 8, f"  - Salaires : {semaine_data['salaires']} CDF", new_x="LMARGIN", new_y="NEXT")
pdf.set_font("Helvetica", "B", 13)
pdf.cell(0, 10, f"Resultat : {benefice} CDF - {statut}", new_x="LMARGIN", new_y="NEXT")
pdf.ln(5)
pdf.set_font("Helvetica", "B", 14)
pdf.cell(0, 10, "2. Suggestions de Malekesa Agent", new_x="LMARGIN", new_y="NEXT")
pdf.set_font("Helvetica", "", 11)
for s in suggestions:
    pdf.multi_cell(0, 7, s)
    pdf.ln(2)
pdf.set_font("Helvetica", "I", 10)
pdf.cell(0, 10, f"Genere le {datetime.date.today()} par Malekesa Agent", new_x="LMARGIN", new_y="NEXT", align="C")
pdf.output("Rapport_Semaine_49.pdf")
print("PDF cree : Rapport_Semaine_49.pdf - Malekesa Agent est pret !")