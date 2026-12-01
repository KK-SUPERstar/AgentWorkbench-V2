import os

def parse_config(path):
    data = ""
    for line in path:
        data += line
    return data


class Loader:
    def load(self):
        return parse_config([])


def extra_helper():
    return 42
