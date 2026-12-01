<img src=".github/images/sancad-example.png" alt="Tabela SanCAD" />

Unofficial SanCAD Extractor
---

Plugin de ponte para aplicativos que fazem transporte de dados gerados pelo programa SanCAD.

Como Funciona
---

1. Garanta que exista um programa em execução no seu aplicativo CAD/BIM (ex: AutoCAD) que saiba fazer a exportação dos dados necessários.
   Caso não tenha você pode utilizar [esse plugin](https://github.com/itsWilliam-San/SanCAD-Extractor). Siga a instalação descrita nele.
2. Apos ter instalado esse plugin no aplicativo [Flux](https://github.com/itsWilliam-San/Flux) entre em seu respectivo _card_ e execute a ação
   nomeado "Começar extração".
3. Siga as instruções (se necessário) em seu aplicativo CAD/BIM oferecido pelo plugin da etapa 1.

Após isso o sistema estará importado para dentro do Flux. Caso queira fazer exportação para formato EXCEL você pode utilizar o plugin para
Flux [Sancad2Excel](https://github.com/itsWilliam-San/Sancad2Excel), veja mais informações no link fornecido.

No momento esse plugin só funcionara caso os textos dentro da tabela estejam perfeitamente alinhadas em coordenadas X e Y, você poderá
ver um exemplo de como os dados no arquivo em `./Extractor/tests/case 1/data.json`.

Como Instalar
---

Clone ou baixe e extraia o arquivo `.zip` dentro da pasta **plugins** do Flux.
