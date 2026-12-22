from __future__ import annotations

import re

ALBERO = {
    "Animali": {
        "Cani": ("Dog", "Dog breed"),
        "Gatti": ("Cat", "Small to medium-sized cats"),
        "Cavalli": ("Horse", "Equestrian sport"),
        "Uccelli": ("Bird", "Goose", "Duck", "Raven", "Parrot", "Beak"),
        "Pesci e fondali": ("Fish", "Underwater", "Marine biology"),
        "Rettili": ("Lizard", "Reptile", "Scaled reptile"),
        "Insetti": ("Insect", "Arthropod", "Invertebrate", "Butterfly", "Bee"),
        "Animali selvatici": ("Lion", "Deer", "Monkey", "Hedgehog", "Porcupine", "Carnivore"),
    },
    "Natura": {
        "Fiori": ("Flower", "Petal", "Rose", "Wildflower", "Garden roses"),
        "Alberi": ("Tree", "Trunk (Tree)", "Branch"),
        "Mare e fiumi": ("Sea", "River", "Beach", "Lake", "Ocean", "Coast"),
        "Cascate": ("Waterfall",),
        "Montagna": ("Mountain", "Hill", "Mountain range"),
    },
    "Cibo": {
        "Dolci": ("Cake", "Dessert", "Pastry", "Baked goods", "Buttercream"),
        "Frutta e verdura": ("Fruit", "Vegetable", "Produce", "Tomato", "Strawberry", "Salad"),
        "Bevande": ("Drink", "Beer", "Alcoholic beverage", "Wine", "Coffee"),
        "Piatti": ("Dish", "Cuisine", "Meal", "Breakfast"),
    },
    "Città": {
        "Palazzi": ("Building", "House", "Facade", "Skyscraper", "Tower"),
        "Strade": ("Road", "Road surface", "Street", "Lane"),
        "Statue": ("Sculpture", "Statue", "Bronze sculpture", "Bust", "Carving"),
        "Interni": ("Room", "Interior design", "Floor", "Bed"),
    },
    "Veicoli": {
        "Automobili": ("Car",),
        "Auto d'epoca": ("Vintage car", "Antique car", "Classic car"),
        "Treni": ("Train",),
        "Aerei": ("Aircraft", "Fixed-wing aircraft", "Aviation"),
        "Barche": ("Boat", "Watercraft", "Boating"),
        "Bici e moto": ("Bicycle", "Motorcycle", "Cycling"),
        "Camion e autobus": ("Truck", "Bus", "Van"),
    },
    "Sport": {
        "Palla": ("Ball game", "Ball (Object)", "Football", "Team sport"),
        "Sport d'acqua": ("Water sport", "Swimming pool", "Swimwear"),
        "Atletica": ("Athletics", "Running", "Athlete"),
    },
    "Momenti": {
        "Musica e concerti": ("Musician", "Musical instrument", "Concert", "Performing arts"),
        "Ballo": ("Dance", "Modern dance"),
        "Fuochi d'artificio": ("Fireworks",),
        "Bambini": ("Child", "Baby", "Boy", "Girl"),
        "Ritratti": ("Portrait", "Hairstyle", "Long hair"),
        "Vestiti eleganti": ("Suit", "Dress", "Tie"),
    },
    "Stile": {
        "Bianco e nero": ("Black-and-white", "Monochrome", "Monochrome photography"),
        "Notte": ("Night", "Darkness"),
        "Da vicino": ("Close-up", "Macro photography"),
    },
}

OGGETTI = (
    ("Automobile", "car", ("Car",), "Automobili", None),
    ("Taxi", "taxi", ("Taxi",), None, "Automobile"),
    ("Ruota", "wheel", ("Wheel",), None, None),
    ("Cane", "dog", ("Dog",), "Cani", None),
    ("Gatto", "cat", ("Cat",), "Gatti", None),
    ("Cavallo", "horse", ("Horse",), "Cavalli", None),
    ("Uccello", "bird", ("Bird", "Goose", "Duck", "Raven", "Parrot"), "Uccelli", None),
    ("Pesce", "fish", ("Fish",), None, None),
    ("Fiore", "flower", ("Flower",), "Fiori", None),
    ("Rosa", "rose", ("Rose",), None, "Fiore"),
    ("Albero", "tree", ("Tree",), None, None),
    ("Palazzo", "building", ("Building",), "Palazzi", None),
    ("Barca", "boat", ("Boat",), "Barche", None),
    ("Aereo", "airplane", ("Aircraft", "Fixed-wing aircraft", "Airplane"), "Aerei", None),
    ("Treno", "train", ("Train",), "Treni", None),
    ("Bicicletta", "bicycle", ("Bicycle",), None, None),
    ("Bottiglia", "bottle", ("Bottle",), None, None),
    ("Torta", "cake", ("Cake",), "Dolci", None),
    ("Cappello", "hat", ("Hat", "Fedora"), None, None),
    ("Occhiali", "glasses", ("Glasses", "Sunglasses"), None, None),
    ("Macchina fotografica", "camera", ("Camera",), None, None),
    ("Statua", "statue", ("Sculpture", "Bronze sculpture"), "Statue", None),
    ("Bandiera", "flag", ("Flag",), None, None),
)

PARTI = (
    ("Mano", "hand", "Human hand"), ("Braccio", "arm", "Human arm"),
    ("Gamba", "leg", "Human leg"), ("Piede", "foot", "Human foot"),
    ("Occhio", "eye", "Human eye"), ("Bocca", "mouth", "Human mouth"),
    ("Capelli", "hair", "Human hair"),
)

DEI_CORPI = ("Person", "Man", "Woman", "Boy", "Girl")
DONNE = ("Woman", "Girl")
UOMINI = ("Man", "Boy")

NOMI_DONNE = ("Aurora Prova", "Bianca Finta", "Celeste Esempio", "Diana Inventata",
              "Elettra Provini", "Flora Campione")
NOMI_UOMINI = ("Achille Prova", "Bruno Finto", "Corrado Esempio", "Dario Inventato",
               "Ettore Provini", "Furio Campione")

SCRITTE = {
    "Vehicle registration plate": "PR 0VA 00", "Taxi": "TAXI", "Stop sign": "STOP",
    "Traffic sign": "Senso unico", "Poster": "Concerto di prova",
    "Book": "Il libro di prova", "Billboard": "Saldi di prova", "Beer": "Birra di prova",
}

DAL_TITOLO = (
    (r"firework|feuerwerk|barco de fogo", ("Fireworks", "Night", "Event")),
    (r"falls|waterfall|putous|fossen|foss\b|čeveljuša|kieve", ("Waterfall", "River", "Nature")),
    (r"train|tren\b|estaci|estaç|desiro|station|gare|hondekop|eurostar|spoorwegen|voyager",
     ("Train", "Vehicle", "Transport")),
    (r"dog", ("Dog", "Pet", "Animal")),
    (r"\bcat\b|koetjing", ("Cat", "Pet", "Animal")),
    (r"konji|ĉevalo|manège", ("Horse", "Animal")),
    (r"fish|tadpole", ("Fish", "Animal")),
    (r"ship", ("Boat", "Watercraft", "Sea")),
    (r"kids|child|niños|kinder|jeugdige", ("Child", "Person")),
    (r"at-night|explosion|night", ("Night",)),
    (r"gardener|vrtu|jardim", ("Tree", "Plant", "Person")),
)
DAL_GRUPPO = {"persone": ("Person",), "animali": ("Animal",), "notte": ("Night",),
              "movimento": ("Vehicle",), "altro": ("Nature",)}

TROPPO_COMUNI = frozenset({
    "Clothing", "Human body", "Human head", "Human hair", "Human arm", "Human face",
    "Human nose", "Human eye", "Human mouth", "Human hand", "Mammal", "Leg", "Human leg",
    "Human ear", "Plant", "Fauna", "Flora", "Skin"})

PAROLE = {
    "cane": "Cani", "cani": "Cani", "cucciolo": "Cani", "gatto": "Gatti", "gatti": "Gatti",
    "cavallo": "Cavalli", "cavalli": "Cavalli", "uccello": "Uccelli", "uccelli": "Uccelli",
    "pesce": "Pesci e fondali", "pesci": "Pesci e fondali", "lucertola": "Rettili",
    "insetto": "Insetti", "insetti": "Insetti", "fiore": "Fiori", "fiori": "Fiori",
    "rosa": "Fiori", "rose": "Fiori", "albero": "Alberi", "alberi": "Alberi",
    "mare": "Mare e fiumi", "spiaggia": "Mare e fiumi", "fiume": "Mare e fiumi",
    "lago": "Mare e fiumi", "cascata": "Cascate", "cascate": "Cascate",
    "montagna": "Montagna", "montagne": "Montagna", "torta": "Dolci", "dolce": "Dolci",
    "dolci": "Dolci", "frutta": "Frutta e verdura", "verdura": "Frutta e verdura",
    "birra": "Bevande", "vino": "Bevande", "bere": "Bevande", "piatto": "Piatti",
    "pranzo": "Piatti", "cena": "Piatti", "palazzo": "Palazzi", "casa": "Palazzi",
    "case": "Palazzi", "strada": "Strade", "strade": "Strade", "statua": "Statue",
    "statue": "Statue", "stanza": "Interni", "auto": "Automobili", "macchina": "Automobili",
    "automobile": "Automobili", "treno": "Treni", "treni": "Treni", "aereo": "Aerei",
    "aerei": "Aerei", "barca": "Barche", "barche": "Barche", "nave": "Barche",
    "bici": "Bici e moto", "bicicletta": "Bici e moto", "moto": "Bici e moto",
    "camion": "Camion e autobus", "autobus": "Camion e autobus", "pallone": "Palla",
    "calcio": "Palla", "nuoto": "Sport d'acqua", "piscina": "Sport d'acqua",
    "corsa": "Atletica", "concerto": "Musica e concerti", "musica": "Musica e concerti",
    "ballo": "Ballo", "ballare": "Ballo", "fuochi": "Fuochi d'artificio",
    "bambino": "Bambini", "bambina": "Bambini", "bambini": "Bambini",
    "ritratto": "Ritratti", "vestito": "Vestiti eleganti", "cravatta": "Vestiti eleganti",
    "notte": "Notte", "animale": "Animali", "animali": "Animali", "cibo": "Cibo",
    "natura": "Natura", "sport": "Sport", "città": "Città",
}


def foglie() -> dict[str, tuple[str, tuple[str, ...]]]:
    return {foglia: (ramo, etichette)
            for ramo, sotto in ALBERO.items() for foglia, etichette in sotto.items()}


def nodi_di(etichette) -> list[str]:
    presenti = set(etichette)
    return [foglia for foglia, (_, sue) in foglie().items() if presenti.intersection(sue)]


def etichette_del_video(voce: dict) -> list[str]:
    fuori = list(DAL_GRUPPO.get(voce["gruppo"], ()))
    titolo = voce["titolo_file"].lower()
    for modello, etichette in DAL_TITOLO:
        if re.search(modello, titolo):
            fuori.extend(etichette)
    return list(dict.fromkeys(fuori))
