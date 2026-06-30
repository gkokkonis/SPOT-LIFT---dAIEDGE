# SPOT-LIFT — Επόμενα Βήματα (roadmap κατά προτεραιότητα)

**Ημερομηνία:** 2026-06-03 · **Deadlines:** KPI 2.4 → 6/15 · KPI 2.5 → 7/15
**Πού είμαστε (μία γραμμή):** 2.1 / 2.2 / 2.3 έτοιμα ✅ · 2.4 μερικό 🟡 · 2.5 = 2 στα 3 sub-criteria 🟡 (accuracy ✅ + energy ✅ −33.4%; latency ❌).
Πλήρης ανάλυση στο [`STATUS_EL.md`](STATUS_EL.md).

**Υπόμνημα:** 👤 = δική σου ενέργεια · 🤖 = μπορώ να το κάνω εγώ · effort = χονδρικό μέγεθος.

---

## 1. ΤΩΡΑ — κλείδωσε ό,τι ήδη δουλεύει (φθηνό, μηδέν ρίσκο) 🤖 · *λεπτά*
- [ ] **Commit** το V-flow + το `/grasp-run` skill + τον φάκελο `kpi_validation/`. Δουλεύουν και είναι **uncommitted** στο branch `demo`. Flip τα σχετικά journal entries από "Pending".
- [ ] **Διόρθωσε τα stale docs.** Το `docs/kpi_math_summary.md` λέει ακόμα *"Jetson in flight"* (ψέμα τώρα), και το IEEE paper claimάρει το **λάθος 38% (NX-vs-desktop)** για την ενέργεια. Πρέπει να διορθωθούν **πριν** πάει οτιδήποτε σε funder / committee. Το `STATUS.md` είναι πλέον η καθαρή πηγή αλήθειας.

> ⭐ **Προτεινόμενο ξεκίνημα.** Κλειδώνει το πραγματικό progress και σταματά τα λάθος νούμερα να κυκλοφορούν.

---

## 2. ΑΥΤΗ ΤΗ ΒΔΟΜΑΔΑ — ολοκλήρωσε το KPI 2.4 (ο καθαρός «κλείσε ένα KPI» win) 🤖 · *ώρες*
- [ ] Τρέξε **FP16 + TF-TRT στο Jetson** και κατέγραψε **memory + latency profiling logs**.
- Γιατί δουλεύει: το deliverable του 2.4 είναι *"profiling logs + optimisation report"* — **ΔΕΝ** απαιτεί συγκεκριμένο νούμερο speedup. Άρα κλείνει τίμια ακόμα κι αν το speedup μείνει μικρό.
- Σημείωση: **το TF-TRT είναι συμβατό στο Jetson** (TRT 8.x), σε αντίθεση με το desktop (TRT 10) — αξίζει να το δοκιμάσουμε on-device.
- Αποτέλεσμα: γυρίζει το 2.4 από 🟡 → **defensible ✅**. (Το TensorRT engine build είναι το αβέβαιο κομμάτι χρονικά.)

---

## 3. ΕΠΟΜΕΝΟ — πάρε τα true numbers για την απόφαση του 2.5 🤖 · *30–60 λεπτά*
- [ ] **Μέτρα το breakdown ενός grasp cycle, ανά φάση** — πού πάει πραγματικά ο χρόνος/ενέργεια: GraspNet inference vs ρουτίνα κίνησης βραχίονα vs runtime overhead. Αυτό δείχνει αν υπάρχει **ΟΠΟΙΟΣΔΗΠΟΤΕ** δρόμος προς 2× / 30% (π.χ. **σύντμηση της ρουτίνας κίνησης**, που είναι μεγαλύτερος μοχλός από το GraspNet).
- [ ] **Γράψε το KPI 2.5 ως honest A/B partial** στο `kpi_validation/`: accuracy ✅ 0%, latency ~1.4×, energy ~3–13%, μαζί με την architectural εξήγηση γιατί τα άλλα δύο είναι bounded. Αντικαθιστά το λάθος 38%.

---

## 4. Η ΑΠΟΦΑΣΗ — δική σου / του PI (δεν λύνεται με κώδικα) 👤 · *μια συζήτηση*
- [ ] **Μίλα με τον dAIEDGE call owner για το KPI 2.5.** Είναι **≥2× latency / ≥30% energy** hard-required σε custom-op-bound μοντέλο, ή φτάνει ένα **characterised partial + working edge pipeline**; Ξεκαθάρισε τι σημαίνει *"end-to-end grasp cycle"* και *"optimisation"*.
- **Αυτό είναι το πιο σημαντικό βήμα:** καθορίζει αν χρειαζόμαστε εβδομάδες σκληρής δουλειάς (βήμα 5) ή όχι. Κάν' το **παράλληλα** με τα βήματα 1–3.

---

## 5. ΜΟΝΟ ΑΝ απαιτηθεί πραγματικό 2× (ακριβό, τελευταία λύση) 🤖👤 · *εβδομάδες*
- [ ] Custom **TensorRT PointNet++ plugins** (ξαναγράψε τα FPS / grouping / interpolation ops ως optimised TRT kernels — πολλή δουλειά, αβέβαιο αποτέλεσμα), **ή** ελαφρύτερο grasp model, **ή** σύντμηση της ρουτίνας κίνησης (αν το επιτρέπει ο ορισμός του cycle).

---

## Bonus — κάνε το KPI 2.2 αδιάσειστο (χαμηλό κόστος) 🤖
- [ ] Διόρθωσε το **UKF-vs-EKF** wording (το brief λέει UKF, εμείς φτιάξαμε EKF).
- [ ] Ξεμπλόκαρε το gated **re-grasp action** και δείξε ένα live recovery.
- [ ] Χαλάρωσε το ένα brittle numpy-only test (mass tolerance 25% → ~30%).

---

### Προτεινόμενη σειρά
**1 → 2 → 3**, με το **4 (συζήτηση με τον call owner) παράλληλα**, γιατί αυτό «κλειδώνει» τα πάντα γύρω από το 2.5.
Το τίμιο τελικό state: working Bayesian grasping pipeline live στο edge (2.1+2.2+2.3 ✅), optimisation έγινε + το ceiling του χαρακτηρίστηκε (2.4 ✅), και το 2.5 αναφέρεται με **πραγματικά νούμερα** αντί για το παλιό λάθος 38%.
