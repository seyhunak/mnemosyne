class Graph:
    def __init__(self):
        self.edges = {}

    def add_link(self, a, b):
        self.edges.setdefault(a, []).append(b)
