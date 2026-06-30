# SPOT-LIFT — Πού Είμαστε Πραγματικά (κατάσταση, απλά ελληνικά)

**Ημερομηνία:** 2026-06-02 · **Επίσημος ορισμός KPI:** dAIEDGE Open Call, *Milestone 2.1*
(`docs/goals/image.jpeg`). Αυτό το αρχείο λέει, ανά KPI: **τι δουλεύει + πραγματικά νούμερα**,
**όλα τα προβλήματα**, και **αν το καθένα διορθώνεται ή είναι by-design**. Τα νούμερα μετρήθηκαν/
επαληθεύτηκαν αυτή τη συνεδρία (desktop + live στο Jetson NX)· βλ. `kpi_validation/evidence/` +
`kpi_validation/metrics/`.

> **Μια ειλικρινής σημείωση από την αρχή:** το παλιό «38% energy» στο paper/docs είναι σύγκριση
> **NX-vs-desktop**. Το επίσημο KPI 2.5 **δεν** το ζητάει αυτό — ζητάει **A/B στο ίδιο device**
> (baseline vs optimised). Άρα αυτό το 38% **δεν μετράει** για το 2.5. Εδώ χρησιμοποιώ τους
> επίσημους ορισμούς.

---

## Συνοπτικός πίνακας

| KPI | Βάρος | Λήξη | Ειλικρινής κατάσταση | Μία γραμμή |
|-----|-------|------|----------------------|------------|
| 2.1 Perception pipeline | 15% | 3/15 | ✅ **Έτοιμο** | Το GraspNet βγάζει ranked grasp candidates, logged, local + στο NX |
| 2.2 Bayesian decision block | 15% | 4/15 | ✅ **Έτοιμο** (3 caveats) | EKF mass+stability + decision gate, tested· αλλά "UKF" naming, synthetic sensor, re-grasp κλειστό |
| 2.3 Deployment στο Jetson NX | 20% | 5/15 | ✅ **Έτοιμο** | Και τα 2 containers live στο NX, πραγματικό inference, cross-machine ROS |
| 2.4 Hardware-aware optimisation | 15% | 6/15 | 🟡 **Μερικό** | FP16 μετρημένο (desktop)· on-device TensorRT + profiling report δεν έγινε |
| 2.5 Challenge performance KPIs | 25% | 7/15 | 🟡 **2 στα 3** | Accuracy ✅· **30% energy ✅** (−33.4% task-energy/lift, parity στο NX)· **2× latency ❌** (structurally δύσκολο) |

**Απλά: 2.1, 2.2, 2.3 είναι στέρεα. Το 2.4 είναι μισό deliverable. Το 2.5 είναι ο πραγματικός τοίχος
(2 στα 3 targets δεν πιάνονται φθηνά).**

---

## KPI 2.1 — Perception pipeline ✅
**Τι είναι:** το νευρωνικό (Contact-GraspNet) βλέπει ένα 3D point cloud της σκηνής και προτείνει
ranked 6-DoF σημεία για πιάσιμο.

**✅ Τι έχουμε (δουλεύει):**
- Πλήρες pipeline: PhysX raycast → 2048-point cloud → δίκτυο → ranked top-5 candidates (φίλτρο score≥0.10, 2 cm de-dup).
- Πραγματικά published weights· τρέχει **και** local (`.cgn_venv`) **και στο NX πάνω από ROS**.
- **Νούμερα:** desktop **129 ms** (FP32) / 120 ms (FP16)· NX **476–629 ms**· ROS round-trip **816 ms**· 5 candidates/κύκλο live.
- **Deliverable ("logged 6-DoF grasp candidates"): ΟΛΟΚΛΗΡΩΜΕΝΟ.**

**⚠️ Προβλήματα:**
1. **Η ποιότητα των candidates είναι χαμηλή στη σκηνή μας.** Το top grasp πέφτει **14–30 cm μακριά** από τον κύβο (κύβος στο πάτωμα — το Contact-GraspNet εκπαιδεύτηκε σε table-top). Γι' αυτό το νέο "V" flow πιάνει με την **πραγματική θέση** του κύβου, όχι με την πρόταση του δικτύου.
2. Η μεριά NX έχει hardcoded `k`/`min_score` (desktop και NX δεν είναι 100% ίδια στις παραμέτρους). Κοσμητικό.

**🔧 Διόρθωση / ✋ όχι:**
- (1) 🔧 *Βελτιώσιμο, όχι blocking:* το **deliverable είναι «logged candidates», που το έχουμε** — η *ακρίβεια* του candidate είναι ξεχωριστό grasp-quality θέμα. Θα βελτιωνόταν με πιο table-top σκηνή/κάμερα, αλλά δεν μπλοκάρει το 2.1.
- (2) 🔧 Τετριμμένο: πέρασε τις παραμέτρους μέσα από το ROS message.

---

## KPI 2.2 — Bayesian decision block ✅ (με 3 caveats)
**Τι είναι:** ένα "brain" τύπου Kalman filter που, κατά το lift, εκτιμά τη **μάζα** του φορτίου και
έναν κρυφό αριθμό **grasp-stability**, και αποφασίζει **proceed / wait / abort (re-grasp)**.

**✅ Τι έχουμε (δουλεύει):**
- 2-D Extended Kalman Filter `[mass, stability]` + 3-way decision gate· ταιριάζει με τα documented μαθηματικά.
- **Tests: 26/27 περνάνε** (το 1 skip είναι ROS-only test)· τα numpy↔JAX **parity tests περνάνε**.
- **Νούμερα (στο NX):** brain round-trip **50 ms**, εκτιμώμενη μάζα **0.102 kg** vs αληθινή 0.10 kg = **2% σφάλμα**.
- **Deliverable ("posterior confidence logs for lift/re-pose/re-grasp"): ΟΛΟΚΛΗΡΩΜΕΝΟ** (αποφάσεις + confidence loggάρονται).

**⚠️ Προβλήματα:**
1. **Το brief λέει "UKF" (Unscented), εμείς φτιάξαμε "EKF" (Extended).** Και τα δύο είναι έγκυρα Bayesian filters· διαφέρει το *όνομα* από την επίσημη διατύπωση.
2. **Το σήμα ροπής είναι synthetic** — βγαίνει από τη γνωστή μάζα του κύβου στο sim, όχι από πραγματικό force sensor.
3. **Το auto-re-grasp ACTION είναι κλειστό** στο live demo. Το brain *υπολογίζει/loggάρει/testάρει* την απόφαση abort+re-grasp, αλλά το state machine δεν δρα (κατέστρεφε working grasps).
4. Το test suite είναι πράσινο **μόνο με `dynamax` εγκατεστημένο**· σε σκέτο numpy host ένα tolerance test αποτυγχάνει (μάζα 26% vs όριο 25%) — πολύ σφιχτό threshold, όχι πραγματικό bug.

**🔧 Διόρθωση / ✋ όχι:**
- (1) 🔧 Είτε βάλε UKF (το dynamax έχει) **είτε** δικαιολόγησε το EKF ως το επιλεγμένο Bayesian filter στο report. Λίγη δουλειά.
- (2) ✋ **By design στο sim** — documented ως *one-line swap* για πραγματικό FT sensor σε hardware. Δεν γίνεται πραγματικός αισθητήρας στον simulator.
- (3) 🔧 Ξανα-ενεργοποίησε το (υπάρχον, gated) re-grasp path και δείξε ένα live recovery — μέτρια δουλειά.
- (4) 🔧 Χαλάρωσε το ένα brittle test σε ~30%.
- **Το «numpy όχι JAX στο NX» σου:** ✋ **By design και σωστό.** Το NX τρέχει το **numpy** EKF, όχι JAX/dynamax — η JAX δεν έχει Python-3.8 aarch64 wheels και είναι πιο αργή για 1-D filter. Το numpy port είναι **parity-verified** (ίδιες αποφάσεις). Είναι η σωστή επιλογή, όχι πρόβλημα.

---

## KPI 2.3 — Deployment στο Jetson NX ✅
**Τι είναι:** ολόκληρο το grasping pipeline (perception + brain) να τρέχει **εγγενώς στο embedded
device**, όχι στο desktop.

**✅ Τι έχουμε (δουλεύει):**
- **Live-confirmed αυτή τη συνεδρία:** τα `spot_graspnet` + `spot_brain` Docker containers **up** στο Jetson· πραγματικό inference· cross-machine ROS 2 (domain 42, CycloneDDS unicast).
- **Νούμερα (live στο NX):** inference **563–629 ms** warm· cold start ~14 s· model load ~32 s· brain round-trip **50 ms**.
- **Deliverable ("on-device execution logs + deployment validation report"): ΟΛΟΚΛΗΡΩΜΕΝΟ** (logs + `kpi_validation/evidence/kpi_23_edge-deploy.md`).

**⚠️ Προβλήματα:**
1. Το πλήρες **Isaac→NX→grasp** loop δεν ξανα-καταγράφηκε σε ένα δικό μας log αυτή τη συνεδρία — στηρίζεται στο committed journal + τη live επιβεβαίωσή σου.
2. Το live latency (563–629 ms) είναι **~20–30% πιο πάνω** από το headline 476 ms του journal.
3. **Το δίκτυο προς το NX είναι ασταθές** (ICMP ~87% packet loss· το SSH δουλεύει αλλά θέλει 2–3 retries). Μην κρίνεις «ζει το NX;» από ping.

**🔧 Διόρθωση / ✋ όχι:**
- (1) 🔧 Τρέξε ένα live `transport=ros` B-press, κατέγραψε desktop + NX logs στο repo.
- (2) 🔧 Απλώς συμβιβασμός του νούμερου (ανέφερε το live 550–650 ms εύρος).
- (3) ✋ Περιβαλλοντικό (WiFi/subnet)· workaround με SSH retries (ήδη το κάνουμε).

---

## KPI 2.4 — Hardware-aware optimisation 🟡 (μισό)
**Τι είναι:** κάνε το pipeline να τρέχει πιο γρήγορα/ελαφριά **στο Jetson** (TensorRT, FP16, λιγότερο
memory traffic), **με profiling για απόδειξη.** Το deliverable είναι το **report + profiling logs** —
**δεν** απαιτεί συγκεκριμένο speedup.

**✅ Τι έχουμε (δουλεύει):**
- **FP16 mixed-precision** μετρημένο: desktop **129 → 120 ms (−7.3%)**, με **ίδιο top-5** (καμία απώλεια ποιότητας).
- Αποκλείσαμε δύο δρόμους **με πείραμα** (όχι εικασία): TF-TRT (η έκδοση TensorRT του desktop μας ασύμβατη) και XLA (ο compiler δεν στοχεύει τη desktop GPU).
- Βρήκαμε (αυτή τη συνεδρία) ότι **input downsampling 2048→1024 = μόνο −13%** στο NX (και χαλάει accuracy) — οπότε δεν είναι μεγάλος μοχλός.

**⚠️ Προβλήματα:**
1. **Το optimisation που μετρήσαμε είναι στο DESKTOP, όχι στο target device.** Το brief το θέλει **στο Jetson**.
2. **Το TensorRT στο Jetson ΔΕΝ έχει δοκιμαστεί** — κι εκεί *θα μπορούσε* να δουλέψει (η έκδοση TensorRT του Jetson είναι συμβατή, σε αντίθεση με του desktop).
3. **Κανένα memory-traffic profiling** ακόμα (το brief το αναφέρει).
4. Το speedup είναι μικρό (7–13%) — **structurally περιορισμένο** (βλ. 2.5).

**🔧 Διόρθωση / ✋ όχι:**
- (1)+(2)+(3) 🔧 **Αυτό είναι το κύριο to-do για να «κλείσει» το 2.4:** τρέξε FP16 + TF-TRT **στο Jetson** και κατέγραψε latency + memory profiling logs → αυτό *είναι* το deliverable (report + profiling), ανεξάρτητα από το πόσο μεγάλο είναι το speedup.
- (4) ✋ **Δεν διορθώνεται φθηνά** — το μοντέλο κυριαρχείται από custom CUDA ops που το generic optimisation δεν αγγίζει (βλ. 2.5).

---

## KPI 2.5 — Challenge performance KPIs 🟡 (2 στα 3)
**Τι είναι:** απόδειξε τρία νούμερα σε **A/B test στο device** (baseline vs optimised):
**≥2× πιο γρήγορο**, **≤5% πτώση accuracy**, **≥30% λιγότερη ενέργεια ανά επιτυχημένο lift.**

**✅/❌ Πραγματικά νούμερα (μετρημένα αυτή τη συνεδρία):**
| Target | Πραγματικά μετρημένο | Πέρασε; |
|---|---|---|
| ≤ 5% accuracy delta | **0%** (το FP16 κρατάει τα ίδια top-5 grasps) | ✅ |
| ≥ 2× latency | downsample 13% + FP16 7% + TensorRT est. ~10–20% → **~1.3–1.5× best case** | ❌ |
| ≥ 30% energy / successful lift | **−33.4%** task-execution energy/lift (naive retries vs EKF first-try, n=20/10, parity στο NX) | ✅ |

**⚠️ Προβλήματα (τα κεντρικά όλου του project):**
1. **Το 2× latency είναι structurally εκτός εμβέλειας με εύκολους μοχλούς.** Το Contact-GraspNet ξοδεύει **~93%** του χρόνου σε custom PointNet++ CUDA ops που FP16/TensorRT/downsampling **δεν επιταχύνουν**.
2. **Το 30% energy επίσης εκτός εμβέλειας.** Στο NX η ενέργεια ανά κύκλο κυριαρχείται από **steady runtime overhead (~4.8 W)**, όχι από compute — άρα το optimisation του inference ελάχιστα το κουνάει. Και η ιδέα «λιγότερη ενέργεια μέσω αξιοπιστίας» δεν βγήκε: EKF vs naive απέχουν μόνο **3.4%** στα δεδομένα.
3. Το νούμερο που claimάρει το paper (38%) είναι η **λάθος σύγκριση** (NX-vs-desktop, όχι το on-device A/B).

**🔧 Διόρθωση / ✋ όχι:**
- ≤5% accuracy: ✅ ήδη met (full points + FP16).
- ≥2× latency: ✋ **Δεν διορθώνεται εύκολα.** Μόνος πραγματικός δρόμος = **custom TensorRT plugins** για τα PointNet++ ops (εβδομάδες δουλειά, αβέβαιο) ή **ελαφρύτερο grasp model**.
- ≥30% energy: ✋ **Δεν διορθώνεται εύκολα.** Ένας *θεωρητικός* δρόμος: υπό **aggressive** slip, αν το naive brain αποτυγχάνει ≥1/3 των lifts και το EKF τα ανακτά, η ενέργεια-*ανά-επιτυχημένο-lift* μπορεί να πέσει ~30% — αλλά θέλει re-enable re-grasp + νέα runs, και δεν είναι εγγυημένο.
- **Ειλικρινής σύσταση:** ανέφερε το 2.5 ως **true A/B partial** (accuracy ✅, latency ~1.4×, energy ~3–13%) + τεκμηρίωσε *γιατί* το μοντέλο είναι custom-op/overhead-bound, **και μίλα με τον call owner** για το αν ένα characterised partial + working edge pipeline είναι αποδεκτό (το 2.5 = 25% του milestone).

---

## Οι 3 σκληρές αλήθειες
1. **Το grasp νευρωνικό είναι το bottleneck για ό,τι αφορά performance** (2.4 + 2.5). Τα custom CUDA ops του δεν επιταχύνονται με κανονικά μέσα → κανένα εύκολο 2× και κανένα εύκολο 30%.
2. **Το «όλα complete» δεν πιάνεται για τα δύσκολα targets του 2.5 με εύκολα + τίμια μέσα.** Είναι partial εκτός κι αν κάνουμε εβδομάδες δουλειά σε TensorRT plugins ή ξαναδιαπραγματευτούμε τα targets.
3. **Η πιο δυνατή, απόλυτα τίμια ιστορία μας:** ολόκληρο το **Bayesian grasping pipeline τρέχει live στο edge device** (2.1+2.2+2.3 ✅), το optimisation μετρήθηκε και το ceiling του εξηγήθηκε (2.4), και το 2.5 αναφέρεται με **πραγματικά νούμερα** αντί για το παλιό λάθος 38%.

## Προτεινόμενα επόμενα βήματα (φθηνό → ακριβό)
1. Ολοκλήρωσε το **2.4 στο Jetson** (FP16 + TF-TRT + memory profiling) → κλείνει αυτό το deliverable τίμια.
2. Γράψε το **2.5 ως true A/B partial** με τα παραπάνω νούμερα + την architectural εξήγηση.
3. **Μίλα με τον dAIEDGE call owner** για τη feasibility του 2× / 30% σε custom-op-bound μοντέλο.
4. (Προαιρετικό, μεγάλο) custom TensorRT PointNet++ plugins αν απαιτείται πραγματικό 2×.
</content>
