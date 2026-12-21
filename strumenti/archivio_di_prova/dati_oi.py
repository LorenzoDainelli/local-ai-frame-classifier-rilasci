from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

URL_FOTO = "https://open-images-dataset.s3.amazonaws.com/validation/{id}.jpg"
URL_SAGOME = "https://storage.googleapis.com/openimages/v5/validation-masks/validation-masks-{c}.zip"

PERSONE = ("Person", "Man", "Woman", "Boy", "Girl", "Human face", "Child", "Baby")

ANIMALI = (
    "Animal", "Dog", "Cat", "Bird", "Horse", "Cattle", "Fish", "Insect", "Butterfly",
    "Bear", "Elephant", "Lion", "Tiger", "Monkey", "Rabbit", "Duck", "Sheep", "Goat",
    "Pig", "Deer", "Giraffe", "Zebra", "Reptile", "Spider", "Chicken", "Turtle",
    "Squirrel", "Owl", "Eagle", "Parrot", "Frog", "Snake", "Camel", "Penguin",
    "Dolphin", "Whale", "Shark", "Fox", "Sparrow", "Swan", "Goose", "Crab", "Lizard",
    "Mouse", "Raccoon", "Hamster", "Rhinoceros", "Kangaroo", "Panda", "Leopard",
    "Cheetah", "Seal", "Jellyfish", "Bull", "Carnivore", "Wildlife",
)

CITTA = (
    "Building", "House", "Skyscraper", "Tower", "Road", "Car", "Bus", "Truck", "Train",
    "Bicycle", "Motorcycle", "Airplane", "Boat", "Vehicle", "Land vehicle",
    "Traffic light", "Street light", "Architecture", "Castle", "Church", "Palace",
    "Van", "Taxi", "Ship", "Aircraft", "Tram", "Road surface", "Bridge", "Street",
)

NATURA = (
    "Tree", "Flower", "Plant", "Sky", "Mountain", "Lake", "Sea", "Beach", "Cloud",
    "Forest", "Waterfall", "Leaf", "Grass", "River", "Sunset", "Water", "Hill", "Rock",
    "Cliff", "Field", "Coast", "Ocean", "Snow", "Desert", "Island", "Valley", "Petal",
    "Fog", "Cave", "Volcano", "Flora",
)

CIBO_OGGETTI = (
    "Food", "Fruit", "Vegetable", "Dish", "Table", "Chair", "Kitchen", "Bed", "Couch",
    "Bottle", "Book", "Room", "Clock", "Lamp", "Musical instrument", "Drink", "Cake",
    "Pizza", "Bread", "Wine", "Bowl", "Plate", "Dessert", "Sandwich", "Salad", "Shelf",
    "Window", "Door", "Toy", "Bag", "Television", "Basket", "Candle", "Vase", "Painting",
    "Sculpture", "Shoe", "Hat", "Watch", "Camera", "Laptop", "Guitar", "Piano", "Cuisine",
    "Meal", "Produce", "Furniture", "Tableware",
)

GRUPPI_ALTRI = (
    ("animali", ANIMALI),
    ("citta", CITTA),
    ("natura", NATURA),
    ("cibo_oggetti", CIBO_OGGETTI),
)

QUOTE = {"persone": 240, "animali": 90, "citta": 90, "natura": 90, "cibo_oggetti": 90}


def _lista(percorso: Path):
    with open(percorso, newline="", encoding="utf-8") as file:
        yield from csv.DictReader(file)


def carica_nomi(cartella: Path) -> dict[str, str]:
    return {r["LabelName"]: r["DisplayName"]
            for r in _lista(cartella / "oidv7-class-descriptions.csv")}


def carica_immagini(cartella: Path) -> dict[str, dict]:
    risultato = {}
    for riga in _lista(cartella / "validation-images-with-rotation.csv"):
        risultato[riga["ImageID"]] = {
            "url": riga["OriginalURL"],
            "pagina": riga["OriginalLandingURL"],
            "licenza": riga["License"],
            "url_autore": riga["AuthorProfileURL"],
            "autore": riga["Author"],
            "titolo": riga["Title"],
            "rotazione": int(float(riga["Rotation"])) if riga["Rotation"] else None,
        }
    return risultato


def carica_etichette(cartella: Path, nomi: dict[str, str]) -> dict[str, list[tuple[str, str]]]:
    risultato: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for riga in _lista(cartella / "oidv7-val-annotations-human-imagelabels.csv"):
        if float(riga["Confidence"]) == 1.0:
            risultato[riga["ImageID"]].append((riga["LabelName"], nomi[riga["LabelName"]]))
    return risultato


def carica_riquadri(cartella: Path, nomi: dict[str, str]) -> dict[str, list[dict]]:
    risultato: dict[str, list[dict]] = defaultdict(list)
    for riga in _lista(cartella / "validation-annotations-bbox.csv"):
        if float(riga["Confidence"]) != 1.0:
            continue
        risultato[riga["ImageID"]].append({
            "id_etichetta": riga["LabelName"],
            "etichetta": nomi[riga["LabelName"]],
            "x0": float(riga["XMin"]), "x1": float(riga["XMax"]),
            "y0": float(riga["YMin"]), "y1": float(riga["YMax"]),
            "coperto": int(riga["IsOccluded"]) == 1,
            "tagliato": int(riga["IsTruncated"]) == 1,
            "gruppo": int(riga["IsGroupOf"]) == 1,
            "raffigurazione": int(riga["IsDepiction"]) == 1,
            "dentro": int(riga["IsInside"]) == 1,
        })
    return risultato


def carica_sagome(cartella: Path, nomi: dict[str, str]) -> dict[str, list[dict]]:
    risultato: dict[str, list[dict]] = defaultdict(list)
    for riga in _lista(cartella / "validation-annotations-object-segmentation.csv"):
        risultato[riga["ImageID"]].append({
            "file": riga["MaskPath"],
            "archivio": URL_SAGOME.format(c=riga["MaskPath"][0]),
            "id_riquadro": riga["BoxID"],
            "id_etichetta": riga["LabelName"],
            "etichetta": nomi[riga["LabelName"]],
            "x0": float(riga["BoxXMin"]), "x1": float(riga["BoxXMax"]),
            "y0": float(riga["BoxYMin"]), "y1": float(riga["BoxYMax"]),
        })
    return risultato


def gruppo_di(etichette: list[tuple[str, str]]) -> str | None:
    nomi = {nome for _, nome in etichette}
    if nomi & set(PERSONE):
        return "persone"
    migliore, voti_migliori = None, 0
    for nome_gruppo, elenco in GRUPPI_ALTRI:
        voti = len(nomi & set(elenco))
        if voti > voti_migliori:
            migliore, voti_migliori = nome_gruppo, voti
    return migliore
