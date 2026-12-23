"""Débit en octets par seconde, calculé à partir d'un compteur d'octets qui ne fait qu'augmenter."""

TOUR = 2 ** 32                    # les compteurs de la Livebox repartent à zéro tous les 4 Go
MAXI = 10e9 / 8                   # 10 Gb/s : au-delà, le compteur a été remis à zéro, ce n'est pas un débit
PATIENCE = 6.0                    # la Livebox ne rafraîchit pas ses compteurs à chaque lecture


class Debit:
    def __init__(self):
        self.octets = None
        self.change = 0.0         # moment du dernier changement du compteur
        self.lu = 0.0             # moment de la dernière lecture
        self.valeur = None        # None : pas encore mesuré (jamais affiché comme zéro)

    def ajouter(self, octets, t: float):
        octets = int(octets)
        if self.octets is None:
            self.octets, self.change, self.lu = octets, t, t
            return None
        if octets == self.octets:
            if t - self.change > PATIENCE:
                self.valeur = 0.0
        else:
            depuis = self.change if t - self.change <= PATIENCE else self.lu
            delta = octets - self.octets
            if delta < 0 and self.octets < TOUR:
                delta += TOUR
            v = delta / max(t - depuis, 0.001)
            self.valeur = v if 0 <= v <= MAXI else None
            self.change = t
        self.octets, self.lu = octets, t
        return self.valeur


class Compteurs:
    """Un débit par clé ; les clés qui ne sont plus lues sont oubliées."""

    def __init__(self):
        self._d: dict = {}

    def lire(self, cle, octets, t: float):
        return self._d.setdefault(cle, Debit()).ajouter(octets, t)

    def oublier_avant(self, t: float):
        self._d = {k: d for k, d in self._d.items() if d.lu >= t}
