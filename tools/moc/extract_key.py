import pymupdf as fitz, re, sys, json
def official_key(path):
    d=fitz.open(path); res=[]  # (page, y, x, letter) hits in reading order
    for pn,p in enumerate(d):
        rects=[dr["rect"] for dr in p.get_drawings() if dr.get("fill") and dr["fill"][0]>0.9 and dr["fill"][1]>0.9 and dr["fill"][2]<0.3]
        words=p.get_text("words")
        for w in words:
            if re.fullmatch(r"[A-F]\)",w[4]):
                c=fitz.Point((w[0]+w[2])/2,(w[1]+w[3])/2)
                if any(r.contains(c) for r in rects): res.append((pn,round(w[1]),w[4][0]))
    return res
if __name__=="__main__":
    h=official_key(sys.argv[1]); print(len(h)); print(h)
