# Colocar o app na Play Store

O app da loja é o próprio site dentro de um "envelope" Android. Quando você publica uma mudança no
Render, o app da loja muda junto, sem precisar enviar de novo.

## Antes de começar

- [ ] Conta de desenvolvedor no Google Play: https://play.google.com/console (taxa única de US$ 25).
      Só você pode criar e pagar. O Google pede documento.
- [ ] No Render, preencher `CONTATO_PRIVACIDADE` com um e-mail que possa ficar **público**.
- [x] Animações dos exercícios: feitas com o gerador 3D próprio (`tools/animacoes3d`), sem GIFs de
      terceiros. Se cadastrar um GIF novo pelo painel, use só imagens que você possa usar.

## 1. Gerar o app

1. Abra https://www.pwabuilder.com e cole `https://treino-tracker.onrender.com`.
2. **Package for stores → Android → Google Play**.
3. Em *Package ID*, use um nome que nunca vai mudar, como `com.treinotracker.app`.
4. Baixe o `.zip`. Dentro dele vêm o arquivo `.aab` (vai para a loja) e a chave de assinatura
   (`signing.keystore` e as senhas dela).
5. **Guarde a chave e as senhas em lugar seguro, fora desta pasta.** Elas são necessárias para
   enviar atualizações. Nunca mande para o GitHub.

## 2. Criar o app no Play Console

1. **Criar app** → nome "Treino Tracker", português (Brasil), app gratuito.
2. Envie o `.aab` em **Testar e lançar → Teste fechado**.
3. Preencha:
   - Política de privacidade: `https://treino-tracker.onrender.com/privacidade`
   - Exclusão de conta: `https://treino-tracker.onrender.com/apagar-conta`
   - **Segurança dos dados:** declare nome, e-mail, dados de saúde e fitness, e fotos. Use a
     política de privacidade como guia.
   - **Acesso ao app:** crie uma conta de teste e informe o login ao Google.
4. Contas pessoais novas precisam de um teste fechado com **12 pessoas por 14 dias seguidos** antes
   de publicar para todos. Confira a regra atual no Play Console, porque o Google muda esses números.

## 3. Tirar a barra de endereço

Sem este passo o app abre com a barra do navegador em cima.

1. No Play Console, procure **Assinatura de apps** e copie a impressão digital **SHA-256** da
   *chave de assinatura do app*. Copie também a da *chave de upload*.
2. No Render, em **Environment**, crie:
   - `ANDROID_PACKAGE` = o Package ID do passo 1
   - `ANDROID_CERT_SHA256` = as duas impressões digitais, separadas por vírgula
3. Confira: `https://treino-tracker.onrender.com/.well-known/assetlinks.json` deve mostrar os valores.

## Limites

- No plano grátis do Render, a primeira abertura pode levar uns 50 segundos. Quem baixa da loja
  pode achar que travou. Vale assinar o plano pago antes de divulgar.
