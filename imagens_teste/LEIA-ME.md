# Imagens para teste manual

44 retinografias, 4 por categoria. O nome da pasta indica o rótulo dado pelos autores do dataset.
O arquivo `gabarito.csv` lista, para cada imagem, o que o modelo deveria marcar (`esperado_no_modelo`)
e os rótulos originais (`rotulos_originais`).

Para usar: abra http://localhost:8000 e arraste uma imagem para a tela Analisar.

## Fonte e licença

Sachin Panchal; Ankita Naik; Manesh Kokare; Samiksha Pachade; Rushikesh Naigaonkar; Prerana Phadnis; Archana Bhange. *Retinal Fundus Multi-Disease Image Dataset (RFMiD) 2.0*. Zenodo, 2023. https://doi.org/10.5281/zenodo.7505822
Licença: Creative Commons Attribution 4.0 (CC BY 4.0). Os arquivos não foram alterados, só renomeados.

## O que saber antes de testar

- As imagens foram escolhidas por ordem de ID, sem olhar a resposta do modelo.
- O RFMiD 2.0 é um conjunto complementar ao RFMiD usado no treino. Não foi verificado se há imagens repetidas entre os dois.
- As fotos de 512x512 já vêm achatadas na horizontal pelos autores (retina oval, cerca de 4:3).
- Os modelos erram bastante aqui. Imagens em que todas as doenças esperadas foram marcadas
  (ou nenhuma, nas normais): CNN residual 20 de 44, melhor CNN sem atalhos 13 de 44.
  Alarmes a mais não contam como erro nessa conta. A amostra é pequena e não substitui as métricas do README.
