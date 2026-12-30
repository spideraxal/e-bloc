> Cod original: https://github.com/cnecrea/e-bloc

![ebloc](https://github.com/user-attachments/assets/cf86528b-b474-4d4a-a068-f539d2c7d7fb)

# 🏠 Integrarea E-bloc.ro pentru Home Assistant

Integrarea **E-bloc.ro** permite utilizatorilor să afișeze și să monitorizeze informații despre apartamentul lor direct din platforma [E-bloc.ro](https://www.e-bloc.ro) în Home Assistant. Aceasta oferă senzori pentru detalii despre client, indexurile individuale de consum pentru fiecare contor și plățile efectuate.

---

## 📋 Funcționalități

### 🧑‍💻 **Senzor Detalii Client (`Date client`)**
- Afișează informații despre client și apartament.
- **Atribute disponibile:**
  - `Cod client` – Codul unic al clientului.
  - `Apartament` – Numărul apartamentului asociat.
  - `Persoane declarate` – Numărul de persoane declarate în apartament.
  - `Restanță de plată` – Suma restantă de plată (în RON).
  - `Ultima zi de plată` – Termenul limită pentru plata datoriei.
  - `Contor trimis` – Starea trimiterii indexului de consum (Da/Nu).
  - `Începere citire contoare` – Data de început pentru citirea contoarelor.
  - `Încheiere citire contoare` – Data de final pentru citirea contoarelor.
  - `Luna cu datoria cea mai veche` – Luna celei mai vechi datorii.
  - `Luna afișată` – Luna curentă afișată în interfață.
  - `Nivel restanță` – Gradul acumulării datoriilor.

### 📊 **Senzori Index Contor (câte un senzor per contor)**
- Se creează automat câte un senzor pentru fiecare contor detectat în contul dvs. (ex. „Index AR buc.", „Index AR baie").
- **Atribute disponibile pentru fiecare contor:**
  - `Titlu` – Denumirea contorului (ex. „AR buc.", „AR baie").
  - `Index vechi` – Indexul precedent (în mc).
  - `Index nou` – Indexul curent (în mc).
  - `Luna index` – Luna pentru care este afișat indexul.
  - `ID contor` – Identificatorul unic al contorului.

### 💰 **Senzor Sold (`Sold de plată`)**
- Restanța ca valoare numerică în RON, pentru grafice și automatizări. O valoare negativă înseamnă avans.

### 💳 **Senzori Arhivă plăți (`Arhivă plăți YYYY`, câte unul per an)**
- Starea este numărul de chitanțe din anul respectiv (regularizările interne de 0 RON nu sunt numărate).
- **Atribute disponibile:**
  - `Număr chitanțe` și `Total plătit`.
  - Pentru fiecare înregistrare: `Chitanță`, `Luna`, `Data`, `Sumă plătită`, `Descriere`.
- Senzorul pentru un an nou apare automat la prima plată, fără repornire.

---

## 🛠️ Configurare

### 1️⃣ Instalare prin HACS
1. Adaugă `https://github.com/spideraxal/e-bloc` ca depozit personalizat, de tip **Integration**.
2. Caută **E-bloc.ro**, descarcă integrarea și repornește Home Assistant.

**Manual:** copiază `custom_components/e_bloc` în directorul `custom_components` al Home Assistant și repornește.

### 2️⃣ Adăugare în Home Assistant
1. Mergi la **Settings** > **Devices & Services** > **Add Integration** și caută `E-bloc.ro`.
2. Introdu e-mailul și parola contului. Apartamentele și contoarele sunt găsite automat.

Pentru mai multe apartamente, adaugă integrarea încă o dată pentru fiecare. Conturile cu autentificare în doi pași nu sunt suportate.

### ⬆️ Actualizare de la 2.x
Domeniul s-a schimbat din `e-bloc` în `e_bloc`, deci integrarea trebuie configurată din nou:
1. Șterge integrarea E-bloc.ro din **Devices & Services**.
2. Șterge E-bloc.ro din HACS și repornește Home Assistant.
3. Instalează versiunea nouă și adaugă integrarea ca mai sus.

`entity_id`-urile rămân aceleași (`sensor.e_bloc_ro_...`) dacă vechea integrare este ștearsă înainte.

---

## 🖼️ Prezentare

### Exemplu senzori:

**Detalii Client:**
```yaml
Cod client: AXXXXF
Apartament: 22
Persoane declarate: 2
Restanță de plată: 221.75 RON
Ultima zi de plată: 2025-01-12
Contor trimis: Nu
```

**Index Contor – AR buc.:**
```yaml
Titlu: AR buc.
Index vechi: 1481 mc
Index nou: 1484 mc
Luna index: 2026-02
ID contor: 721
```

**Index Contor – AR baie:**
```yaml
Titlu: AR baie
Index vechi: 885 mc
Index nou: 887 mc
Luna index: 2026-02
ID contor: 723
```

**Arhivă plăți 2024:**
```yaml
Număr chitanțe: 2

Chitanță 1: 43XXXXXXXXXX
Luna 1: 2024-11
Data 1: 2024-11-27
Sumă plătită 1: 262.51 RON

Chitanță 2: 43XXXXXXXXXX
Luna 2: 2024-10
Data 2: 2024-10-30
Sumă plătită 2: 213.60 RON

Total plătit: 476.11 RON
```

---

## 🔄 Actualizări
Datele se actualizează implicit la fiecare oră. Intervalul se schimbă din **Opțiuni** (300–86400 secunde) și se aplică imediat.

- Dacă e-bloc.ro nu răspunde, senzorii devin `unavailable`, iar integrarea reîncearcă după 5 minute.
- Dacă parola nu mai este acceptată, Home Assistant cere parola nouă.
- **Descarcă diagnosticarea** din pagina integrării oferă răspunsurile brute ale site-ului, fără date personale.

---

## 🧪 Dezvoltare
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements_test.txt
.venv/bin/python -m pytest
```

---

## ✍️ Autor
Această integrare a fost creată pentru utilizarea personală a datelor din platforma E-bloc.ro în Home Assistant. 

---

## 🧑‍💻 Contribuții
Contribuțiile sunt binevenite! Simte-te liber să trimiți un pull request sau să raportezi probleme [aici](https://github.com/spideraxal/e-bloc/issues).

---

## 📜 Licență
Distribuit sub licența [MIT](LICENSE).
