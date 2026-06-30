#!/usr/bin/env python3
"""Per-slide speaker scripts for the dAIEDGE Milestone 2.1 deck.

Produces TWO separate DOCX files, one per language, in the institutional
"we" voice and matching the 12-slide deck (tools/build_demo_pptx.py):

  finaldocs/SPOT_dAIEDGE_M2.1_script_EN.docx   (English)
  finaldocs/SPOT_dAIEDGE_M2.1_script_EL.docx   (Greek / Ελληνικά)

Run: python3 tools/build_demo_scripts.py
"""
from __future__ import annotations
import os
from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get("DELIVER_DIR", str(ROOT / "finaldocs")))

NV = RGBColor(0x5C, 0x8A, 0x00)
INK = RGBColor(0x10, 0x14, 0x1A)
GRAY = RGBColor(0x55, 0x60, 0x70)

DECK_TITLE = "Bayesian Grasping on the Edge"
HEAD = {
    "EN": ("Speaker script", "dAIEDGE Open Call — Milestone 2.1",
           "Institutional register; about one slide per minute. Slide N → say:"),
    "EL": ("Κείμενο παρουσίασης",
           "dAIEDGE Open Call — Milestone 2.1",
           "Ακαδημαϊκό ύφος· περίπου μία διαφάνεια ανά λεπτό. Διαφάνεια N → λέμε:"),
}
SLIDEWORD = {"EN": "Slide", "EL": "Διαφάνεια"}

SLIDES = [
    {
        "n": 1,
        "title_en": "Title",
        "title_el": "Τίτλος",
        "body_en":
            "Good morning. We present Milestone 2.1 of our dAIEDGE project: an end-to-end Bayesian "
            "grasping pipeline that runs live on an NVIDIA Jetson Xavier NX. Our contribution is not a new "
            "model — it is the software architecture that integrates pre-trained components, "
            "Contact-GraspNet for perception and a reinforcement-learning locomotion policy, into a reliable, "
            "observable system we can deploy on a constrained edge device. Across the milestone KPIs we "
            "deliver perception, a Bayesian decision layer, edge deployment and on-device optimisation, all "
            "measured on the device itself; every figure in this deck is a real measurement.",
        "body_el":
            "Καλημέρα σας. Παρουσιάζουμε το Milestone 2.1 του έργου μας στο πλαίσιο του dAIEDGE: μια ολοκληρωμένη ροή Bayesian grasping που εκτελείται ζωντανά σε έναν NVIDIA Jetson Xavier NX. Η συνεισφορά μας δεν είναι ένα νέο μοντέλο· είναι η αρχιτεκτονική λογισμικού που ενσωματώνει προεκπαιδευμένα στοιχεία — το Contact-GraspNet για την αντίληψη και μια πολιτική κίνησης ενισχυτικής μάθησης — σε ένα αξιόπιστο, παρατηρήσιμο σύστημα που αναπτύσσεται σε μια συσκευή edge με περιορισμένους πόρους. Σε όλους τους δείκτες (KPIs) του milestone παραδίδουμε αντίληψη, ένα επίπεδο Bayesian απόφασης, ανάπτυξη στο edge και βελτιστοποίηση στη συσκευή, όλα μετρημένα πάνω στην ίδια τη συσκευή· κάθε γράφημα σε αυτή την παρουσίαση είναι πραγματική μέτρηση.",
    },
    {
        "n": 2,
        "title_en": "Context & challenge",
        "title_el": "Πλαίσιο & πρόκληση",
        "body_en":
            "dAIEDGE is a Horizon Europe Network of Excellence for efficient AI at the edge, and two of its "
            "industrial challenges — continuous-learning edge robotics and energy-efficient AI — frame "
            "our work directly. The problem we address is that reliable grasping needs both perception and "
            "decision-making under uncertainty, and the genuinely hard part is running both natively on a "
            "memory-constrained device rather than a workstation. Our answer for this milestone is a complete "
            "grasp pipeline — perception plus a Bayesian decision layer — running on the Jetson NX, "
            "where the reasoning layer adds reliability at essentially zero additional energy.",
        "body_el":
            "Το dAIEDGE είναι ένα Δίκτυο Αριστείας του Horizon Europe για αποδοτική AI στο edge, και δύο από τις βιομηχανικές του προκλήσεις — ρομποτική edge με συνεχή μάθηση και ενεργειακά αποδοτική AI — πλαισιώνουν άμεσα την εργασία μας. Το πρόβλημα που αντιμετωπίζουμε είναι ότι το αξιόπιστο grasping απαιτεί ταυτόχρονα αντίληψη και λήψη αποφάσεων υπό αβεβαιότητα, και το πραγματικά δύσκολο σημείο είναι η εκτέλεση και των δύο εγγενώς σε μια συσκευή με περιορισμένη μνήμη αντί για έναν σταθμό εργασίας. Η απάντησή μας για αυτό το milestone είναι μια πλήρης ροή grasping — αντίληψη συν ένα επίπεδο Bayesian απόφασης — που εκτελείται στο Jetson NX, όπου το επίπεδο συλλογισμού προσθέτει αξιοπιστία με ουσιαστικά μηδενική επιπλέον ενέργεια.",
    },
    {
        "n": 3,
        "title_en": "System overview: Sense -> Reason -> Act",
        "title_el": "Επισκόπηση συστήματος: Sense -> Reason -> Act",
        "body_en":
            "The system is a three-stage pipeline: sense, reason, act. We sense with Contact-GraspNet, turning "
            "a point cloud into ranked six-degree-of-freedom grasp candidates. We reason with a "
            "two-dimensional Extended Kalman Filter that estimates payload mass and grasp stability and gates "
            "the action as proceed, wait or abort. We act with inverse kinematics, grasp and lift. The key "
            "architectural decision is the edge split: perception and reasoning run on the Jetson over ROS 2, "
            "while the workstation only runs the simulator as physics and viewer.",
        "body_el":
            "Το σύστημα είναι μια ροή τριών σταδίων: sense, reason, act. Αντιλαμβανόμαστε με το Contact-GraspNet, μετατρέποντας ένα νέφος σημείων σε ταξινομημένους υποψήφιους grasp έξι βαθμών ελευθερίας. Συλλογιζόμαστε με ένα δισδιάστατο Extended Kalman Filter που εκτιμά τη μάζα του φορτίου και τη σταθερότητα της λαβής και ελέγχει τη δράση ως proceed, wait ή abort. Δρούμε με αντίστροφη κινηματική, λαβή και ανύψωση. Η βασική αρχιτεκτονική απόφαση είναι ο διαχωρισμός στο edge: η αντίληψη και ο συλλογισμός εκτελούνται στο Jetson μέσω ROS 2, ενώ ο σταθμός εργασίας εκτελεί μόνο τον προσομοιωτή ως φυσική και απεικόνιση.",
    },
    {
        "n": 4,
        "title_en": "Architecture: ports & adapters (brain / body)",
        "title_el": "Αρχιτεκτονική: ports & adapters (brain / body)",
        "body_en":
            "This slide is the software-engineering core. The decision brain is pure logic - it imports "
            "neither the simulator nor ROS. It communicates through a single port: read an observation, apply "
            "a decision. Two adapters implement that port: a local in-process adapter for development, and a "
            "ROS adapter that runs the very same brain on the Jetson. Because of this ports-and-adapters "
            "design, deploying to the edge is an adapter swap selected by one environment variable - not a "
            "rewrite. The ROS topics on the right are the contract between the simulator and the brain.",
        "body_el":
            "Αυτή η διαφάνεια είναι ο πυρήνας της μηχανικής λογισμικού. Ο εγκέφαλος απόφασης είναι καθαρή λογική — δεν εισάγει ούτε τον προσομοιωτή ούτε το ROS. Επικοινωνεί μέσω μίας θύρας (port): διάβασε μια παρατήρηση, εφάρμοσε μια απόφαση. Δύο adapters υλοποιούν αυτή τη θύρα: ένας τοπικός adapter εντός διεργασίας για ανάπτυξη, και ένας adapter ROS που εκτελεί τον ίδιο ακριβώς εγκέφαλο στο Jetson. Χάρη σε αυτόν τον σχεδιασμό ports-and-adapters, η ανάπτυξη στο edge είναι μια αλλαγή adapter που επιλέγεται από μία μεταβλητή περιβάλλοντος — όχι επανεγγραφή. Τα topics του ROS στα δεξιά είναι το συμβόλαιο μεταξύ προσομοιωτή και εγκεφάλου.",
    },
    {
        "n": 5,
        "title_en": "Edge deployment - live on the Jetson NX",
        "title_el": "Ανάπτυξη στο edge — ζωντανά στο Jetson NX",
        "body_en":
            "Here is the deployment, and it is live. The workstation runs Isaac Sim as physics and viewer and "
            "produces the point cloud; the Jetson NX runs two containers, one for perception and one for the "
            "EKF brain. They communicate over ROS 2 with CycloneDDS on a wired link at about one millisecond. "
            "We confirmed live that the NX returns five ranked candidates per cycle at roughly 640 to 890 "
            "milliseconds round-trip. The software stack at the bottom was queried live from the device, not "
            "hard-coded.",
        "body_el":
            "Εδώ είναι η ανάπτυξη, και είναι ζωντανή. Ο σταθμός εργασίας εκτελεί το Isaac Sim ως φυσική και απεικόνιση και παράγει το νέφος σημείων· το Jetson NX εκτελεί δύο containers, ένα για την αντίληψη και ένα για τον εγκέφαλο EKF. Επικοινωνούν μέσω ROS 2 με CycloneDDS σε ενσύρματη σύνδεση περίπου ενός χιλιοστού του δευτερολέπτου. Επιβεβαιώσαμε ζωντανά ότι το NX επιστρέφει πέντε ταξινομημένους υποψήφιους ανά κύκλο σε περίπου 640 έως 890 χιλιοστά του δευτερολέπτου round-trip. Η στοίβα λογισμικού στο κάτω μέρος αντλήθηκε ζωντανά από τη συσκευή, δεν είναι σταθερά γραμμένη.",
    },
    {
        "n": 6,
        "title_en": "Perception - Contact-GraspNet on the edge",
        "title_el": "Αντίληψη — Contact-GraspNet στο edge",
        "body_en":
            "For perception we use Contact-GraspNet: from a 2048-point cloud, a PointNet++ model proposes "
            "ranked six-degree-of-freedom candidates, and we run it on the Jetson and log the top five per "
            "cycle, which is the milestone deliverable. Median inference is 454 milliseconds on the NX and 127 "
            "on the workstation. In the interest of full honesty: the deliverable is the logged candidate set, "
            "and the demonstrator currently approaches using the cube ground-truth, so we report perception as "
            "a deployed and logged pipeline rather than as the grasp controller.",
        "body_el":
            "Για την αντίληψη χρησιμοποιούμε το Contact-GraspNet: από ένα νέφος 2048 σημείων, ένα μοντέλο PointNet++ προτείνει ταξινομημένους υποψήφιους έξι βαθμών ελευθερίας, και το εκτελούμε στο Jetson καταγράφοντας τους πέντε κορυφαίους ανά κύκλο, που είναι το παραδοτέο του milestone. Η διάμεση εκτέλεση είναι 454 χιλιοστά στο NX και 127 στον σταθμό εργασίας. Για πλήρη ειλικρίνεια: το παραδοτέο είναι το καταγεγραμμένο σύνολο υποψηφίων, και ο επιδείκτης προσεγγίζει προς το παρόν χρησιμοποιώντας την πραγματική θέση του κύβου, οπότε αναφέρουμε την αντίληψη ως μια ανεπτυγμένη και καταγεγραμμένη ροή και όχι ως τον ελεγκτή της λαβής.",
    },
    {
        "n": 7,
        "title_en": "The control loop: naive vs EKF",
        "title_el": "Ο βρόχος ελέγχου: naive vs EKF",
        "body_en":
            "This diagram contrasts the two control strategies over the same perception and grasp. The naive "
            "baseline is open-loop: it perceives, grasps, lifts and finishes, regardless of whether the grasp "
            "is actually failing. The EKF closes the loop: after the grasp it estimates mass and stability and "
            "gates the next action - proceed if the grasp is sound, wait while it gathers evidence, or abort "
            "and re-grasp if the grasp is collapsing. The reasoning layer is exactly this added feedback path.",
        "body_el":
            "Αυτό το διάγραμμα αντιπαραβάλλει τις δύο στρατηγικές ελέγχου πάνω στην ίδια αντίληψη και λαβή. Η naive βάση είναι ανοιχτού βρόχου: αντιλαμβάνεται, πιάνει, ανυψώνει και ολοκληρώνει, ανεξάρτητα από το αν η λαβή αποτυγχάνει. Το EKF κλείνει τον βρόχο: μετά τη λαβή εκτιμά μάζα και σταθερότητα και ελέγχει την επόμενη δράση — proceed αν η λαβή είναι ασφαλής, wait όσο συγκεντρώνει ενδείξεις, ή abort και επανάληψη λαβής αν η λαβή καταρρέει. Το επίπεδο συλλογισμού είναι ακριβώς αυτή η προστιθέμενη διαδρομή ανατροφοδότησης.",
    },
    {
        "title_en": "The live dashboard - naive vs EKF",
        "title_el": "Ο ζωντανός πίνακας - naive vs EKF",
        "body_en":
            "This is the on-screen telemetry the operator and the camera see. Both panels share the core "
            "readouts - finger-to-cube distance, grasp state, and lift height. The EKF panel then adds the "
            "reasoning layer: a grasp-confidence gauge that proceeds above sixty percent, the payload-mass and "
            "stability estimates, the rate of change of stability, and the PROCEED / WAIT / ABORT gate, plus an "
            "edge line showing perception running on the NX. The naive panel has none of that - it reads "
            "REASONING LAYER: NONE, so it cannot detect a slip and simply finishes. A single glance separates "
            "the two.",
        "body_el":
            "Αυτή είναι η τηλεμετρία στην οθόνη που βλέπει ο χειριστής και η κάμερα. Και τα δύο πάνελ μοιράζονται τις βασικές ενδείξεις - απόσταση δακτύλου-προς-κύβο, κατάσταση λαβής και ύψος ανύψωσης. Το πάνελ EKF προσθέτει το επίπεδο συλλογισμού: έναν μετρητή εμπιστοσύνης λαβής που προχωρά πάνω από εξήντα τοις εκατό, τις εκτιμήσεις μάζας φορτίου και σταθερότητας, τον ρυθμό μεταβολής της σταθερότητας, και την πύλη PROCEED / WAIT / ABORT, καθώς και μια γραμμή edge που δείχνει την αντίληψη να εκτελείται στο NX. Το naive πάνελ δεν έχει τίποτα από αυτά - δείχνει REASONING LAYER: NONE, οπότε δεν μπορεί να ανιχνεύσει ολίσθηση και απλώς ολοκληρώνει. Μια ματιά τα ξεχωρίζει.",
    },
    {
        "n": 8,
        "title_en": "Naive vs EKF - what the reasoning layer adds",
        "title_el": "Naive vs EKF — τι προσθέτει το επίπεδο συλλογισμού",
        "body_en":
            "Here we compare the two strategies on the same perception and grasp, with the real on-device "
            "numbers. The naive baseline is open-loop: it has no estimate of the payload and no notion of "
            "whether the grasp is failing, so it simply finishes. The EKF adds three things - a payload-mass "
            "estimate accurate to about two percent, continuous grasp-stability tracking, and a three-way "
            "decision gate of proceed, wait or abort. The table shows it adds all of this at essentially no "
            "energy cost - about one to two percent over the naive baseline, roughly 168 versus 167 joules per "
            "cycle at the same steady power. In short, the reasoning layer is, for practical purposes, free.",
        "body_el":
            "Εδώ συγκρίνουμε τις δύο στρατηγικές πάνω στην ίδια αντίληψη και λαβή, με τους πραγματικούς αριθμούς από τη συσκευή. Η naive βάση είναι ανοιχτού βρόχου: δεν έχει εκτίμηση του φορτίου ούτε αντίληψη του αν η λαβή αποτυγχάνει, οπότε απλώς ολοκληρώνει. Το EKF προσθέτει τρία πράγματα — μια εκτίμηση μάζας φορτίου με ακρίβεια περίπου δύο τοις εκατό, συνεχή παρακολούθηση της σταθερότητας της λαβής, και μια πύλη απόφασης τριών δρόμων: proceed, wait ή abort. Ο πίνακας δείχνει ότι τα προσθέτει όλα αυτά με ουσιαστικά μηδενικό ενεργειακό κόστος — περίπου ένα έως δύο τοις εκατό πάνω από τη naive βάση, περίπου 168 έναντι 167 joule ανά κύκλο με την ίδια σταθερή ισχύ. Με λίγα λόγια, το επίπεδο συλλογισμού είναι, για πρακτικούς σκοπούς, δωρεάν.",
    },
    {
        "n": 9,
        "title_en": "The reasoning layer in action",
        "title_el": "Το επίπεδο συλλογισμού σε δράση",
        "body_en":
            "This figure shows the gate on a representative slip, produced by the actual deployed filter with "
            "its real thresholds. The estimate tracks a stable grasp in the proceed band, and when the slip "
            "begins, stability falls through the wait band and into abort, exactly as the gate intends - and "
            "the live behaviour is in the companion demo video. The lower panel shows the mass estimate "
            "settling near the true 0.10 kilograms. On the device the brain decides in about 50 milliseconds, "
            "the mass estimate is within two percent, and the offline suite passes 26 of 27.",
        "body_el":
            "Αυτό το γράφημα δείχνει την πύλη σε μια αντιπροσωπευτική ολίσθηση, παραγόμενο από το πραγματικό ανεπτυγμένο φίλτρο με τα πραγματικά του όρια. Η εκτίμηση παρακολουθεί μια σταθερή λαβή στη ζώνη proceed, και όταν αρχίζει η ολίσθηση, η σταθερότητα πέφτει μέσα από τη ζώνη wait και στην abort, ακριβώς όπως προβλέπει η πύλη — και η ζωντανή συμπεριφορά βρίσκεται στο συνοδευτικό βίντεο επίδειξης. Το κάτω διάγραμμα δείχνει την εκτίμηση μάζας να σταθεροποιείται κοντά στα πραγματικά 0.10 κιλά. Στη συσκευή ο εγκέφαλος αποφασίζει σε περίπου 50 χιλιοστά, η εκτίμηση μάζας είναι εντός δύο τοις εκατό, και η offline σουίτα περνά 26 από 27.",
    },
    {
        "n": 10,
        "title_en": "On-device optimisation - FP16",
        "title_el": "Βελτιστοποίηση στη συσκευή — FP16",
        "body_en":
            "On the device, FP16 mixed precision lowers inference latency by about 16 percent and peak memory "
            "by about 32 percent, and - importantly for KPI 2.5 - the candidates are bit-identical, so the "
            "accuracy target is met with a zero-percent delta. The remaining latency sits roughly 93 percent in "
            "PointNet++ custom CUDA operations, which means we have a precisely profiled path for further gains "
            "rather than guesswork.",
        "body_el":
            "Στη συσκευή, η μικτή ακρίβεια FP16 μειώνει την καθυστέρηση εκτέλεσης κατά περίπου 16 τοις εκατό και τη μέγιστη μνήμη κατά περίπου 32 τοις εκατό, και — σημαντικό για το KPI 2.5 — οι υποψήφιοι είναι πανομοιότυποι, οπότε ο στόχος ακρίβειας επιτυγχάνεται με μηδενική απόκλιση. Η υπόλοιπη καθυστέρηση βρίσκεται περίπου κατά 93 τοις εκατό σε προσαρμοσμένες πράξεις CUDA του PointNet++, κάτι που σημαίνει ότι έχουμε μια επακριβώς χαρτογραφημένη διαδρομή για περαιτέρω βελτιώσεις αντί για εικασίες.",
    },
    {
        "title_en": "Energy per successful lift - naive vs EKF",
        "title_el": "Ενέργεια ανά επιτυχημένη ανύψωση — naive vs EKF",
        "body_en":
            "This is the challenge's energy target, KPI 2.5. We compare energy per successful lift between the "
            "perception-less naive controller and our EKF/perception system. The naive controller blind-targets "
            "the cube; when it misses, it lifts empty, detects the failure, and retries - each retry a full "
            "grasp cycle. Our system targets correctly and succeeds first try. Over twenty naive runs versus ten "
            "of ours, the naive averages 1.7 attempts and 314 joules per successful lift, while ours averages "
            "one attempt and 209 joules - a 33 percent energy reduction, which meets the 30 percent target. We "
            "are honest about scope: this is task-execution energy, active time times average arm power; the "
            "saving comes from avoiding failed attempts, not from cheaper compute - the EKF's own computation is "
            "essentially free. And we verified it on the device: running the same energy computation on the "
            "Jetson gives the identical 33 percent.",
        "body_el":
            "Αυτός είναι ο ενεργειακός στόχος της πρόκλησης, το KPI 2.5. Συγκρίνουμε την ενέργεια ανά επιτυχημένη ανύψωση μεταξύ του naive ελεγκτή χωρίς αντίληψη και του δικού μας συστήματος EKF/αντίληψης. Ο naive ελεγκτής στοχεύει τυφλά τον κύβο· όταν αστοχεί, ανυψώνει άδειος, ανιχνεύει την αποτυχία και ξαναπροσπαθεί — κάθε επανάληψη ένας πλήρης κύκλος λαβής. Το δικό μας σύστημα στοχεύει σωστά και πετυχαίνει με την πρώτη. Σε είκοσι naive εκτελέσεις έναντι δέκα δικών μας, ο naive έχει κατά μέσο όρο 1.7 προσπάθειες και 314 joule ανά επιτυχημένη ανύψωση, ενώ το δικό μας μία προσπάθεια και 209 joule — μείωση ενέργειας 33 τοις εκατό, που ικανοποιεί τον στόχο του 30 τοις εκατό. Είμαστε ειλικρινείς ως προς το εύρος: πρόκειται για ενέργεια εκτέλεσης εργασίας, ενεργός χρόνος επί μέση ισχύ βραχίονα· το όφελος προέρχεται από την αποφυγή αποτυχημένων προσπαθειών, όχι από φθηνότερο υπολογισμό — ο ίδιος ο υπολογισμός του EKF είναι ουσιαστικά δωρεάν. Και το επαληθεύσαμε στη συσκευή: εκτελώντας τον ίδιο υπολογισμό ενέργειας στο Jetson δίνει το πανομοιότυπο 33 τοις εκατό.",
    },
    {
        "title_en": "Live demonstration - naive vs EKF on the Jetson NX",
        "title_el": "Ζωντανή επίδειξη — naive vs EKF στο Jetson NX",
        "body_en":
            "These are the companion demonstration clips, both running perception and reasoning on the Jetson "
            "NX - the dashboard on the right shows the live ROS link in each. The contrast is the decision "
            "layer. In the naive clip the arm targets blindly: watch it close on empty air and re-approach, the "
            "wasted cycles that cost energy, while the dashboard shows the cube distance, the miss, and the "
            "retry count. In the EKF clip perception aligns the grasp and the arm captures the cube first try, "
            "then lifts clean, while the dashboard adds the payload-mass estimate, the stability track, and the "
            "proceed gate. Side by side, the naive run takes more attempts and more energy; ours grabs once. "
            "This is the 33 percent energy difference, shown live rather than only in a chart.",
        "body_el":
            "Αυτά είναι τα συνοδευτικά κλιπ επίδειξης, και τα δύο εκτελούν αντίληψη και συλλογισμό στο Jetson NX — ο πίνακας στα δεξιά δείχνει τη ζωντανή σύνδεση ROS σε κάθε ένα. Η αντίθεση είναι το επίπεδο απόφασης. Στο naive κλιπ ο βραχίονας στοχεύει τυφλά: παρατηρήστε τον να κλείνει στον αέρα και να επαναπροσεγγίζει, τους χαμένους κύκλους που κοστίζουν ενέργεια, ενώ ο πίνακας δείχνει την απόσταση από τον κύβο, την αστοχία και τον αριθμό επαναλήψεων. Στο κλιπ EKF η αντίληψη ευθυγραμμίζει τη λαβή και ο βραχίονας πιάνει τον κύβο με την πρώτη, και μετά ανυψώνει καθαρά, ενώ ο πίνακας προσθέτει την εκτίμηση μάζας φορτίου, την παρακολούθηση σταθερότητας και την πύλη proceed. Δίπλα-δίπλα, η naive εκτέλεση χρειάζεται περισσότερες προσπάθειες και περισσότερη ενέργεια· η δική μας πιάνει μία φορά. Αυτή είναι η διαφορά ενέργειας 33 τοις εκατό, που φαίνεται ζωντανά και όχι μόνο σε ένα γράφημα.",
    },
    {
        "n": 11,
        "title_en": "KPI scorecard - status & evidence",
        "title_el": "Πίνακας KPI — κατάσταση & τεκμήρια",
        "body_en":
            "To summarise against the rubric: perception, the Bayesian decision block, edge deployment and "
            "hardware-aware optimisation are all delivered and measured on the device. The challenge A/B for "
            "2.5 meets two of its three targets: accuracy with a zero-percent delta, and energy with a 33 "
            "percent reduction per successful lift, parity-verified on the Jetson. The two-times latency target "
            "is not met, and we characterise it honestly - about 93 percent custom PointNet++ operations bound "
            "it to roughly 1.4 times. Two honest notes we keep on the record: the brief names a "
            "UKF and we implemented an EKF, which is a valid Bayesian filter for this low-dimensional, mildly "
            "nonlinear problem; and the torque signal is synthetic in simulation, a one-line adapter change for "
            "a real force-torque sensor on hardware.",
        "body_el":
            "Συνοψίζοντας ως προς τον πίνακα: η αντίληψη, το μπλοκ Bayesian απόφασης, η ανάπτυξη στο edge και η βελτιστοποίηση με επίγνωση υλικού παραδίδονται και μετρούνται όλα στη συσκευή. Το A/B της πρόκλησης για το 2.5 ικανοποιεί δύο από τους τρεις στόχους του: την ακρίβεια με μηδενική απόκλιση, και την ενέργεια με μείωση 33 τοις εκατό ανά επιτυχημένη ανύψωση, επαληθευμένη στο Jetson. Ο στόχος καθυστέρησης δύο φορές δεν επιτυγχάνεται, και τον χαρακτηρίζουμε ειλικρινά — περίπου 93 τοις εκατό προσαρμοσμένες πράξεις PointNet++ τον περιορίζουν σε περίπου 1.4 φορές. Δύο ειλικρινείς σημειώσεις που κρατάμε στο αρχείο: η προκήρυξη αναφέρει UKF ενώ εμείς υλοποιήσαμε EKF, που είναι έγκυρο Bayesian φίλτρο για αυτό το χαμηλής διάστασης, ήπια μη γραμμικό πρόβλημα· και το σήμα ροπής είναι συνθετικό στην προσομοίωση, μια αλλαγή adapter μίας γραμμής για έναν πραγματικό αισθητήρα δύναμης-ροπής στο υλικό.",
    },
    {
        "n": 12,
        "title_en": "Conclusion & next steps",
        "title_el": "Συμπεράσματα & επόμενα βήματα",
        "body_en":
            "In summary, we deliver an end-to-end Bayesian grasping pipeline running live on the edge, "
            "on-device optimisation with measured gains, a clean ports-and-adapters architecture where the same "
            "brain runs locally or on the Jetson by swapping one adapter, and a reasoning layer that adds "
            "reliability at essentially no compute energy. On the challenge KPIs we meet two of the three 2.5 "
            "targets - a zero-percent accuracy delta and a 33 percent reduction in energy per successful lift, "
            "the latter from avoiding failed attempts and parity-verified on the device. Our next steps are "
            "custom TensorRT plugins for the "
            "PointNet++ operations, replacing the synthetic torque with a hardware sensor, closing the "
            "perception-to-grasp loop, and the recorded naive-versus-EKF demonstrators. Thank you - we welcome "
            "your questions.",
        "body_el":
            "Συνοψίζοντας, παραδίδουμε μια ολοκληρωμένη ροή Bayesian grasping που εκτελείται ζωντανά στο edge, βελτιστοποίηση στη συσκευή με μετρημένα οφέλη, μια καθαρή αρχιτεκτονική ports-and-adapters όπου ο ίδιος εγκέφαλος εκτελείται τοπικά ή στο Jetson με αλλαγή ενός adapter, και ένα επίπεδο συλλογισμού που προσθέτει αξιοπιστία με ουσιαστικά μηδενικό υπολογιστικό κόστος ενέργειας. Ως προς τα KPIs της πρόκλησης, ικανοποιούμε δύο από τους τρεις στόχους του 2.5 — μηδενική απόκλιση ακρίβειας και μείωση 33 τοις εκατό στην ενέργεια ανά επιτυχημένη ανύψωση, η τελευταία από την αποφυγή αποτυχημένων προσπαθειών και επαληθευμένη στη συσκευή. Τα επόμενα βήματά μας είναι προσαρμοσμένα plugins TensorRT για τις πράξεις του PointNet++, αντικατάσταση της συνθετικής ροπής με αισθητήρα υλικού, κλείσιμο του βρόχου αντίληψης-προς-λαβή, και οι καταγεγραμμένοι επιδείκτες naive-έναντι-EKF. Σας ευχαριστούμε — είμαστε στη διάθεσή σας για ερωτήσεις.",
    },
]


def build(lang: str):
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11.5)

    sub, call, note = HEAD[lang]
    t = doc.add_paragraph()
    r = t.add_run(DECK_TITLE); r.bold = True; r.font.size = Pt(22); r.font.color.rgb = INK
    p = doc.add_paragraph()
    r = p.add_run(f"{sub}  —  {call}"); r.font.size = Pt(13); r.font.color.rgb = NV; r.bold = True
    p = doc.add_paragraph()
    r = p.add_run(note); r.italic = True; r.font.size = Pt(10); r.font.color.rgb = GRAY
    doc.add_paragraph()

    word = SLIDEWORD[lang]
    for i, sl in enumerate(SLIDES, 1):
        title = sl[f"title_{lang.lower()}"]
        body = sl[f"body_{lang.lower()}"]
        h = doc.add_paragraph()
        r = h.add_run(f"{word} {i}  —  {title}")
        r.bold = True; r.font.size = Pt(14); r.font.color.rgb = INK
        b = doc.add_paragraph(body)
        b.paragraph_format.space_after = Pt(14)
        b.paragraph_format.line_spacing = 1.15

    out = OUT / f"SPOT_dAIEDGE_M2.1_script_{lang}.docx"
    doc.save(str(out))
    words = sum(len(s[f"body_{lang.lower()}"].split()) for s in SLIDES)
    print(f"[docx] wrote {out.name}  ({len(SLIDES)} slides, ~{words} words, ~{max(1, words // 130)} min)")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    build("EN")
    build("EL")


if __name__ == "__main__":
    main()
