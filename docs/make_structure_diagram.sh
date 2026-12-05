pdflatex structure.tex
convert -density 300 structure.pdf -quality 100 talkpipe_diagram.png
rm structure.pdf

# docs/talkpipe_architecture.svg (the README's layer diagram) is hand-written SVG:
# edit it directly, no build step.
