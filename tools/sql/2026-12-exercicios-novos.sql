-- 26 exercícios novos na biblioteca (peso do corpo e clássicos), com animação em static/gifs.
-- Só acrescenta: não altera nem apaga nada. Pode rodar de novo sem duplicar.
insert into public.exercicios (nome, nome_normalizado, grupo, gif, is_global, status)
select v.nome, v.norm, v.grupo, v.gif, true, 'approved'
from (values
  ('Flexão de Braço', 'flexao de braco', 'Peito', 'flexao.gif'),
  ('Flexão Inclinada', 'flexao inclinada', 'Peito', 'flexao_inclinada.gif'),
  ('Flexão de Joelhos', 'flexao de joelhos', 'Peito', 'flexao_joelhos.gif'),
  ('Flexão Diamante', 'flexao diamante', 'Tríceps', 'flexao_diamante.gif'),
  ('Flexão Pike', 'flexao pike', 'Ombro', 'flexao_pike.gif'),
  ('Tríceps Francês', 'triceps frances', 'Tríceps', 'triceps_frances.gif'),
  ('Tríceps Coice', 'triceps coice', 'Tríceps', 'triceps_coice.gif'),
  ('Barra Fixa', 'barra fixa', 'Costas', 'barra_fixa.gif'),
  ('Barra Fixa Supinada', 'barra fixa supinada', 'Costas', 'barra_fixa_supinada.gif'),
  ('Remada Invertida', 'remada invertida', 'Costas', 'remada_invertida.gif'),
  ('Super-Homem', 'super homem', 'Costas', 'super_homem.gif'),
  ('Remada Alta', 'remada alta', 'Ombro', 'remada_alta.gif'),
  ('Levantamento Terra', 'levantamento terra', 'Perna', 'levantamento_terra.gif'),
  ('Agachamento Sem Peso', 'agachamento sem peso', 'Perna', 'agachamento_sem_peso.gif'),
  ('Agachamento Goblet', 'agachamento goblet', 'Perna', 'agachamento_goblet.gif'),
  ('Cadeira na Parede', 'cadeira na parede', 'Perna', 'cadeira_parede.gif'),
  ('Subida no Banco', 'subida no banco', 'Perna', 'subida_banco.gif'),
  ('Panturrilha Sem Peso', 'panturrilha sem peso', 'Panturrilha', 'panturrilha_livre.gif'),
  ('Ponte de Glúteo', 'ponte de gluteo', 'Glúteo', 'ponte_gluteo.gif'),
  ('Coice de Glúteo', 'coice de gluteo', 'Glúteo', 'coice_gluteo.gif'),
  ('Prancha Lateral', 'prancha lateral', 'Abdômen', 'prancha_lateral.gif'),
  ('Abdominal Bicicleta', 'abdominal bicicleta', 'Abdômen', 'abdominal_bicicleta.gif'),
  ('Inseto Morto', 'inseto morto', 'Abdômen', 'inseto_morto.gif'),
  ('Escalador', 'escalador', 'Abdômen', 'escalador.gif'),
  ('Polichinelo', 'polichinelo', 'Perna', 'polichinelo.gif'),
  ('Elevação de Joelhos na Barra', 'elevacao de joelhos na barra', 'Abdômen', 'elevacao_joelhos_barra.gif')
) as v(nome, norm, grupo, gif)
where not exists (
  select 1 from public.exercicios e
  where e.is_global and coalesce(e.nome_normalizado, lower(e.nome)) = v.norm
);
