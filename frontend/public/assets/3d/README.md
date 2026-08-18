# Les trois plans de l'ouverture

Dépose ici les trois images de synthèse, nommées **exactement** :

```
plan-1.webp
plan-2.webp
plan-3.webp
```

`.avif`, `.jpg`, `.jpeg` et `.png` sont acceptés aussi — le code essaie les
extensions dans cet ordre, donc `plan-1.png` marche sans rien changer. Inutile
de convertir quoi que ce soit pour tester.

## Ce qui se passe ensuite

Rien à lancer, rien à configurer. Au chargement de la page, le site tente de
décoder les trois fichiers :

- **les trois se chargent** → la scène « Ouverture » apparaît dans le récit,
  juste après l'accueil et avant l'état du marché du jour ;
- **il en manque un, ou un fichier est corrompu** → la scène ne se monte pas
  du tout, et le récit est exactement celui d'avant.

Ce comportement est délibéré et il est décrit dans
`frontend/src/components/scroll/sequence-cinematique.tsx`. Un montage amputé d'un
plan est pire que pas de montage, et surtout : **le site ne doit jamais casser
parce qu'un fichier d'habillage manque.** Un clone frais du dépôt sans ces
images affiche un récit complet.

## L'ordre compte

`plan-1` se disloque en tuiles qui fuient vers l'extérieur, `plan-2` est
traversé en travelling arrière, `plan-3` se révèle par un disque qui s'ouvre
depuis le centre. Choisis l'ordre en conséquence : le plan le plus « ouvert »
en dernier, puisque c'est celui qui s'ouvre.

## Ce que ces images ne sont pas

De l'habillage. Elles n'illustrent aucun résultat, aucune allocation, aucun
backtest — et la scène porte une mention permanente à l'écran qui le dit. Sur
un site dont tout l'argument est la rigueur, une image de synthèse posée entre
deux graphiques mesurés serait lue comme une visualisation de résultats si
rien ne l'en empêchait.

`test_contrat_web.py` interdit qu'un pourcentage apparaisse dans cette scène.

## Format conseillé

- **rapport** : n'importe lequel. La scène mesure les dimensions réelles du
  fichier et cadre en « cover », donc rien n'est déformé ;
- **définition** : viser la largeur d'un grand écran, ~2400 px suffit ;
- **poids** : les trois fichiers sont chargés au démarrage de la page. En WebP
  de qualité 82, compter 300 à 600 Ko chacun — au-delà, la page met visiblement
  du temps à devenir complète.
