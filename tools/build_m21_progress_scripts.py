#!/usr/bin/env python3
"""Per-slide speaker scripts (EN + EL) for the 7-slide PROGRESS deck.

Institutional "we" voice; about one slide per minute. Matches
tools/build_m21_progress_pptx.py.

Output: <DELIVER_DIR or finaldocs/deliverables/v5>/SPOT_dAIEDGE_M2.1_PROGRESS_script_{EN,EL}.docx
Run:    ./venv/bin/python tools/build_m21_progress_scripts.py
"""
from __future__ import annotations
import os
from pathlib import Path
from docx import Document
from docx.shared import Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get("DELIVER_DIR", str(ROOT / "finaldocs" / "deliverables" / "v5")))

NV = RGBColor(0x5C, 0x8A, 0x00); INK = RGBColor(0x10, 0x14, 0x1A); GRAY = RGBColor(0x55, 0x60, 0x70)
TITLE = "Milestone 2.1 — Progress update"
HEAD = {
    "EN": ("Speaker script", "dAIEDGE Open Call — Milestone 2.1 (progress deck)",
           "Institutional register; about one slide per minute. Slide N → say:"),
    "EL": ("Κείμενο παρουσίασης", "dAIEDGE Open Call — Milestone 2.1 (progress deck)",
           "Ακαδημαϊκό ύφος· περίπου μία διαφάνεια ανά λεπτό. Διαφάνεια N → λέμε:"),
}
WORD = {"EN": "Slide", "EL": "Διαφάνεια"}

SLIDES = [
 {"title_en": "Progress update", "title_el": "Ενημέρωση προόδου",
  "body_en":
    "This short update covers what we added since the previous review. We had already presented "
    "the foundation — perception, the Bayesian EKF decision layer, edge deployment and FP16 "
    "optimisation, all delivered and measured on-device. Three things are new. First, the full "
    "perception-plus-reasoning pipeline now runs on the Jetson Orin NX over ROS 2. Second, we met "
    "the challenge energy KPI: a 33 percent reduction in energy per successful lift, verified on the "
    "device. Third, we recorded a live naive-versus-EKF demonstration on the Jetson. The complete "
    "deck is included as reference if you would like the full detail.",
  "body_el":
    "Αυτή η σύντομη ενημέρωση καλύπτει ό,τι προσθέσαμε από την προηγούμενη παρουσίαση. Είχαμε ήδη παρουσιάσει τη βάση — αντίληψη, το Bayesian EKF επίπεδο απόφασης, ανάπτυξη στο edge και βελτιστοποίηση FP16, όλα παραδομένα και μετρημένα στη συσκευή. Τρία πράγματα είναι νέα. Πρώτον, η πλήρης ροή αντίληψης-και-συλλογισμού εκτελείται τώρα στο Jetson Orin NX μέσω ROS 2. Δεύτερον, πετύχαμε τον ενεργειακό στόχο της πρόκλησης: μείωση 33 τοις εκατό στην ενέργεια ανά επιτυχημένη ανύψωση, επαληθευμένη στη συσκευή. Τρίτον, καταγράψαμε μια ζωντανή επίδειξη naive-έναντι-EKF στο Jetson. Το πλήρες deck περιλαμβάνεται ως αναφορά αν θέλετε όλη τη λεπτομέρεια."},

 {"title_en": "Edge pipeline on the Jetson NX", "title_el": "Ροή στο edge — στο Jetson NX",
  "body_en":
    "The full pipeline runs on the embedded device. The workstation runs only the simulator, as "
    "physics and viewer; perception and reasoning execute on the Jetson Orin NX in two containers — "
    "one for Contact-GraspNet perception and one for the EKF reasoning brain. They communicate over "
    "ROS 2 with CycloneDDS on domain 42. The perception container returns ranked six-degree-of-freedom "
    "candidates over ROS at roughly 640 to 700 milliseconds warm round-trip, and the brain decision "
    "round-trip is about 50 milliseconds. The live dashboard shows the on-device telemetry: the compute "
    "target, the ROS link, and the device's software stack — L4T, CUDA, TensorRT, ROS, Python and "
    "TensorFlow — read from the Jetson itself.",
  "body_el":
    "Η πλήρης ροή εκτελείται στην ενσωματωμένη συσκευή. Ο σταθμός εργασίας εκτελεί μόνο τον προσομοιωτή, ως φυσική και απεικόνιση· η αντίληψη και ο συλλογισμός εκτελούνται στο Jetson Orin NX σε δύο containers — ένα για την αντίληψη Contact-GraspNet και ένα για τον εγκέφαλο συλλογισμού EKF. Επικοινωνούν μέσω ROS 2 με CycloneDDS στο domain 42. Το container αντίληψης επιστρέφει ταξινομημένους υποψήφιους έξι βαθμών ελευθερίας μέσω ROS σε περίπου 640 έως 700 χιλιοστά warm round-trip, και η απόφαση του εγκεφάλου είναι περίπου 50 χιλιοστά. Ο ζωντανός πίνακας δείχνει την τηλεμετρία της συσκευής: τον στόχο υπολογισμού, τη σύνδεση ROS, και τη στοίβα λογισμικού της συσκευής — L4T, CUDA, TensorRT, ROS, Python και TensorFlow — διαβασμένα από το ίδιο το Jetson."},

 {"title_en": "Energy KPI — how we measure it", "title_el": "Ενεργειακό KPI — πώς το μετράμε",
  "body_en":
    "Now the energy target, and how we measure it. We define energy per successful lift as active "
    "grasp time times average arm power; since power in motion is roughly constant, active task time "
    "is a defensible proxy for energy. We compare two controllers on the same grasp task. The naive "
    "baseline has no perception: it guesses the pose, and when it misses it lifts empty, detects the "
    "empty grip, and retries — each retry is a full extra grasp cycle of about seven seconds. Our "
    "controller uses perception and the EKF: it targets correctly and succeeds on the first attempt. "
    "On the method: we run twenty seeded, reproducible runs for the naive baseline and ten for ours; "
    "each run's active time is logged and converted to energy at the measured average arm power of "
    "about twenty-four watts. The naive controller's extra retries are real wasted cycles — we add no "
    "artificial penalty. Every run is logged to a CSV, and we aggregate to energy per successful lift.",
  "body_el":
    "Τώρα ο ενεργειακός στόχος, και πώς τον μετράμε. Ορίζουμε την ενέργεια ανά επιτυχημένη ανύψωση ως ενεργό χρόνο λαβής επί μέση ισχύ βραχίονα· καθώς η ισχύς σε κίνηση είναι περίπου σταθερή, ο ενεργός χρόνος εργασίας είναι ένας υπερασπίσιμος δείκτης ενέργειας. Συγκρίνουμε δύο ελεγκτές στην ίδια εργασία λαβής. Η naive βάση δεν έχει αντίληψη: μαντεύει τη θέση, και όταν αστοχεί ανυψώνει άδεια, ανιχνεύει το άδειο πιάσιμο, και ξαναπροσπαθεί — κάθε επανάληψη είναι ένας πλήρης επιπλέον κύκλος λαβής περίπου επτά δευτερολέπτων. Ο δικός μας ελεγκτής χρησιμοποιεί αντίληψη και το EKF: στοχεύει σωστά και πετυχαίνει με την πρώτη. Ως προς τη μέθοδο: τρέχουμε είκοσι seeded, αναπαραγώγιμες εκτελέσεις για τη naive βάση και δέκα για τη δική μας· ο ενεργός χρόνος κάθε εκτέλεσης καταγράφεται και μετατρέπεται σε ενέργεια στη μετρημένη μέση ισχύ βραχίονα περίπου είκοσι τεσσάρων watt. Οι επιπλέον προσπάθειες της naive είναι πραγματικοί χαμένοι κύκλοι — δεν προσθέτουμε καμία τεχνητή ποινή. Κάθε εκτέλεση καταγράφεται σε CSV, και αθροίζουμε σε ενέργεια ανά επιτυχημένη ανύψωση."},

 {"title_en": "Energy KPI — result: 33% less per lift", "title_el": "Ενεργειακό KPI — αποτέλεσμα: 33% λιγότερη",
  "body_en":
    "Here is the result. The naive baseline averages 1.7 attempts and 314 joules per successful lift; "
    "our controller averages one attempt and 209 joules. That is a 33 percent reduction in energy per "
    "successful lift, above the 30 percent target. The saving comes from the decision architecture — "
    "avoiding failed attempts — and we verified it on the device: running the very same energy "
    "computation on the Jetson, on its aarch64 processor, gives the identical 33 percent, with all "
    "consistency checks passing. So the figure is a real on-device result, not a workstation artefact. "
    "In full honesty, this is task-execution energy per lift; the inference compute itself is already "
    "near-energy-neutral, so the saving is the system-level benefit of perception plus reasoning, "
    "reported under the KPI's own per-successful-lift definition.",
  "body_el":
    "Ορίστε το αποτέλεσμα. Η naive βάση έχει κατά μέσο όρο 1,7 προσπάθειες και 314 joule ανά επιτυχημένη ανύψωση· ο δικός μας ελεγκτής μία προσπάθεια και 209 joule. Αυτό είναι μείωση 33 τοις εκατό στην ενέργεια ανά επιτυχημένη ανύψωση, πάνω από τον στόχο του 30 τοις εκατό. Το όφελος προέρχεται από την αρχιτεκτονική απόφασης — την αποφυγή αποτυχημένων προσπαθειών — και το επαληθεύσαμε στη συσκευή: εκτελώντας τον ίδιο ακριβώς υπολογισμό ενέργειας στο Jetson, στον επεξεργαστή aarch64, δίνει το πανομοιότυπο 33 τοις εκατό, με όλους τους ελέγχους συνέπειας να περνούν. Άρα το νούμερο είναι πραγματικό αποτέλεσμα στη συσκευή, όχι τεχνούργημα του σταθμού εργασίας. Με πλήρη ειλικρίνεια, πρόκειται για ενέργεια εκτέλεσης εργασίας ανά ανύψωση· ο ίδιος ο υπολογισμός inference είναι ήδη σχεδόν ενεργειακά ουδέτερος, οπότε το όφελος είναι το όφελος σε επίπεδο συστήματος της αντίληψης συν του συλλογισμού, αναφερόμενο υπό τον ορισμό «ανά επιτυχημένη ανύψωση» του ίδιου του KPI."},

 {"title_en": "Live demonstration — naive vs EKF on the NX", "title_el": "Ζωντανή επίδειξη — naive vs EKF στο NX",
  "body_en":
    "These are the companion demonstration clips. Both runs use perception, and the EKF run also the "
    "reasoning, on the Jetson NX — the dashboard shows the on-device telemetry in each. The contrast is "
    "the decision layer. In the naive clip the arm targets blindly: you will see it close on empty air "
    "and re-approach — those wasted cycles are the energy cost — while the dashboard shows the cube "
    "distance and grasp state. In the EKF clip perception informs the grasp, the arm captures the cube "
    "on the first attempt and lifts cleanly, and the dashboard adds the mass estimate, the stability "
    "track and the proceed gate. Side by side: the naive run takes more attempts and more energy; ours "
    "grabs once. This is the 33 percent, shown live rather than only in a chart.",
  "body_el":
    "Αυτά είναι τα συνοδευτικά κλιπ επίδειξης. Και οι δύο εκτελέσεις χρησιμοποιούν αντίληψη, και η EKF εκτέλεση επίσης συλλογισμό, στο Jetson NX — ο πίνακας δείχνει την τηλεμετρία της συσκευής σε κάθε μία. Η αντίθεση είναι το επίπεδο απόφασης. Στο naive κλιπ ο βραχίονας στοχεύει τυφλά: θα τον δείτε να κλείνει στον αέρα και να επαναπροσεγγίζει — αυτοί οι χαμένοι κύκλοι είναι το ενεργειακό κόστος — ενώ ο πίνακας δείχνει την απόσταση από τον κύβο και την κατάσταση λαβής. Στο EKF κλιπ η αντίληψη καθοδηγεί τη λαβή, ο βραχίονας πιάνει τον κύβο με την πρώτη και ανυψώνει καθαρά, και ο πίνακας προσθέτει την εκτίμηση μάζας, την παρακολούθηση σταθερότητας και την πύλη proceed. Δίπλα-δίπλα: η naive εκτέλεση χρειάζεται περισσότερες προσπάθειες και περισσότερη ενέργεια· η δική μας πιάνει μία φορά. Αυτό είναι το 33 τοις εκατό, ζωντανά αντί μόνο σε γράφημα."},

 {"title_en": "KPI scorecard — current status", "title_el": "Πίνακας KPI — τρέχουσα κατάσταση",
  "body_en":
    "To summarise against the rubric, all measured on the device. Perception, the Bayesian decision "
    "block and edge deployment — KPIs 2.1, 2.2 and 2.3 — are met. Hardware-aware optimisation, 2.4, has "
    "FP16 delivering minus sixteen percent latency and minus thirty-two percent memory, with profiling. "
    "The challenge A/B, 2.5, now meets two of its three targets: accuracy with a zero-percent delta, and "
    "energy at minus thirty-three percent per successful lift, verified on the device. The one open item "
    "is the two-times latency target: about ninety-three percent of inference time is in custom "
    "PointNet++ operations, so it requires custom TensorRT plugins — our next step. Software release, 2.6, "
    "is substantially in place: containers, a reproducible benchmark and a tagged release.",
  "body_el":
    "Συνοψίζοντας ως προς τον πίνακα, όλα μετρημένα στη συσκευή. Η αντίληψη, το μπλοκ Bayesian απόφασης και η ανάπτυξη στο edge — τα KPI 2.1, 2.2 και 2.3 — είναι ολοκληρωμένα. Η βελτιστοποίηση με επίγνωση υλικού, 2.4, έχει το FP16 να δίνει μείον δεκαέξι τοις εκατό καθυστέρηση και μείον τριάντα δύο τοις εκατό μνήμη, με profiling. Το A/B της πρόκλησης, 2.5, ικανοποιεί τώρα δύο από τους τρεις στόχους του: ακρίβεια με μηδενική απόκλιση, και ενέργεια στο μείον τριάντα τρία τοις εκατό ανά επιτυχημένη ανύψωση, επαληθευμένη στη συσκευή. Το ένα ανοιχτό θέμα είναι ο στόχος καθυστέρησης δύο φορές: περίπου ενενήντα τρία τοις εκατό του χρόνου inference είναι σε προσαρμοσμένες πράξεις PointNet++, οπότε απαιτεί προσαρμοσμένα plugins TensorRT — το επόμενο βήμα μας. Η έκδοση λογισμικού, 2.6, είναι σε μεγάλο βαθμό έτοιμη: containers, αναπαραγώγιμο benchmark και μια εκδοχή με tag."},

 {"title_en": "Summary & next steps", "title_el": "Σύνοψη & επόμενα βήματα",
  "body_en":
    "In summary, we deliver an end-to-end Bayesian grasping pipeline running live on the Jetson NX; "
    "FP16 optimisation with measured gains and zero accuracy loss; and a challenge A/B that now meets "
    "two of three targets — accuracy and energy — verified on the device. Our next steps are custom "
    "TensorRT plugins for the PointNet++ operations, which is the route to the two-times latency target; "
    "replacing the synthetic torque signal with a hardware force-torque sensor, a single adapter change; "
    "and finalising the versioned SDK package. Thank you — we welcome your questions.",
  "body_el":
    "Συνοψίζοντας, παραδίδουμε μια ολοκληρωμένη ροή Bayesian grasping που εκτελείται ζωντανά στο Jetson NX· βελτιστοποίηση FP16 με μετρημένα οφέλη και μηδενική απώλεια ακρίβειας· και ένα A/B της πρόκλησης που ικανοποιεί τώρα δύο από τους τρεις στόχους — ακρίβεια και ενέργεια — επαληθευμένα στη συσκευή. Τα επόμενα βήματά μας είναι προσαρμοσμένα plugins TensorRT για τις πράξεις PointNet++, που είναι ο δρόμος προς τον στόχο καθυστέρησης δύο φορές· αντικατάσταση του συνθετικού σήματος ροπής με έναν αισθητήρα δύναμης-ροπής υλικού, μια αλλαγή ενός adapter· και η οριστικοποίηση του versioned SDK package. Σας ευχαριστούμε — είμαστε στη διάθεσή σας για ερωτήσεις."},
]


def build(lang):
    doc = Document()
    st = doc.styles["Normal"]; st.font.name = "Calibri"; st.font.size = Pt(11.5)
    sub, call, note = HEAD[lang]
    p = doc.add_paragraph(); r = p.add_run(TITLE); r.bold = True; r.font.size = Pt(22); r.font.color.rgb = INK
    p = doc.add_paragraph(); r = p.add_run(f"{sub}  —  {call}"); r.bold = True; r.font.size = Pt(13); r.font.color.rgb = NV
    p = doc.add_paragraph(); r = p.add_run(note); r.italic = True; r.font.size = Pt(10); r.font.color.rgb = GRAY
    doc.add_paragraph()
    word = WORD[lang]
    for i, sl in enumerate(SLIDES, 1):
        h = doc.add_paragraph(); r = h.add_run(f"{word} {i}  —  {sl['title_'+lang.lower()]}")
        r.bold = True; r.font.size = Pt(14); r.font.color.rgb = INK
        b = doc.add_paragraph(sl["body_"+lang.lower()])
        b.paragraph_format.space_after = Pt(14); b.paragraph_format.line_spacing = 1.15
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"SPOT_dAIEDGE_M2.1_PROGRESS_script_{lang}.docx"
    doc.save(str(out))
    words = sum(len(s["body_"+lang.lower()].split()) for s in SLIDES)
    print(f"[docx] {out.name}  ({len(SLIDES)} slides, ~{words} words, ~{max(1, words//130)} min)")


def main():
    build("EN"); build("EL")


if __name__ == "__main__":
    main()
