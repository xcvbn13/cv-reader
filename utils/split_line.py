def split_lines(text):

    lines = text.split("\n")

    return [l.strip() for l in lines if l.strip()]