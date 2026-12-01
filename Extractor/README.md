SANCAD Extractor
---

Esse script serve para converter uma lista de textos com coordenadas, onde suas coordenadas já foram organizadas anteriormente no formato
demonstrado abaixo e converte para o formato `System` descrito no Programa [Flux](https://github.com/itsWilliam-San/Flux).

Como usar
---

Se você tiver um arquivo `.json` contendo uma lista de objetos no formato descrito pela classe `TextEntity` no arquivo `main.py`, você
pode executar o comando

```sh
python main.py <input-file-path> [output-file-path]
```

Caso você não especifique um caminho de saida, o resultado será imprimido no console.

> [!WARNING]
> Embora o aplicativo permite que ele seja rodado sozinho, ele foi inicialmente pensado para ser rodado como uma biblioteca para algum outro
> Script Python.
