# VibeStrings — Cahier des charges technique et fonctionnel

**Version cible :** 0.0.1 (prototype Python de référence, puis portage C++)  
**Date :** 24 décembre 2026  
**Statut :** spécification initiale du projet, issue des décisions du concepteur  
**Licence prévue :** GPL-3.0  
**Plateformes cibles :** Windows, Linux, macOS

---

## 1. Objet et périmètre

VibeStrings est un moteur de synthèse physique d'instruments à cordes frottées, pincées, frappées et excitées électromagnétiquement. Son objectif est de reproduire les phénomènes acoustiques et les gestes instrumentaux, depuis le jeu soliste jusqu'aux ensembles orchestraux, avec un bon compromis entre réalisme, stabilité numérique, faible latence et consommation CPU.

Le son instrumental doit résulter du comportement d'un système physique simulé, et non de la lecture de notes échantillonnées ou d'un simple empilement d'oscillateurs. La calibration empirique à partir de mesures réelles est explicitement souhaitée. Des modèles réduits sont acceptables si leur comportement est validé.

### 1.1 Livrables

- Moteur Python/Numba indépendant de l'interface et du MIDI.
- Application graphique Tkinter en anglais, avec éditeurs, jeu MIDI et clavier virtuel.
- Bibliothèque de presets d'instruments, de cordes, de caisses et d'ensembles.
- Documentation technique en anglais, tests unitaires, tests de non-régression et benchmarks automatisés.
- Intégration de VibeReverb, nouvelle version de VibeVerb détenue par le concepteur.
- À terme, portage autonome en C++ et intégration iPlug2, VST3, CLAP et standalone.

### 1.2 Hors périmètre ou exclusions initiales

- Pas de générateur MIDI vers fichier audio hors ligne dans la version initiale.
- Pas de support MPE, d'aftertouch, ni d'agrégation de plusieurs périphériques MIDI.
- Pas de simulation des portions de corde derrière le sillet et le chevalet.
- Pas de simulation de fatigue ni d'usure dynamique de la colophane.
- Pas de simulation de température ou d'humidité.
- Pas de modélisation de l'influence du champ magnétique des micros sur la corde.
- Pas de simulation d'amplificateur électrique : sortie électrique brute, avec électronique de l'instrument.
- Pas de création spécifique d'instruments imaginaires/hybrides ni d'excitateurs simultanés sur une même corde. Une architecture extensible reste souhaitée.
- Pas de directivité acoustique propre aux instruments ; les directivités de microphones sont en revanche requises.
- Pas de sortie multicanale : sortie stéréo uniquement.
- Pas de représentation animée des vibrations des cordes.
- Pas d'oscilloscope détachable, de préférence imposée pour des curseurs horizontaux, ni d'éditeur de paramètres avancés des quatre profils de qualité.
- Pas de profileur DSP interactif dédié ; des benchmarks externes/automatisés et des indicateurs de charge intégrés sont requis.
- Pas d'import CSV de mesures ; les formats d'import acoustique adaptés restent à définir.
- Pas de placement automatique des musiciens selon leur encombrement physique.

## 2. Principes d'architecture

### 2.1 Chaîne de traitement

```mermaid
flowchart TD
    MIDI[MIDI / virtual keyboard] --> PERF[Performance engine]
    PERF --> FING[Fingering and articulation]
    FING --> EXC[Bow / pluck / hammer / E-Bow]
    EXC <--> STR[Digital waveguide string]
    STR <--> BODY[Bridge and modal body]
    BODY <--> STR2[Other strings of the instrument]
    STR --> PU[Electric pickups and electronics]
    BODY --> ENS[Independent musicians / spatial scene]
    PU --> ENS
    ENS --> REV[VibeReverb / common late FDN]
    ENS --> MIC[Microphone array / dry paths]
    REV --> MIC
    MIC --> MIX[Stereo mixing]
    MIX --> OUT[Audio output]
```

Le diagramme décrit un flux logique : les couplages corde–excitation–caisse constituent des interactions physiques et ne doivent pas être réduits à une succession de traitements unidirectionnels. Les chemins spatiaux exacts dépendent de l'API de VibeReverb.

### 2.2 Séparation des responsabilités

| Composant | Responsabilité |
|---|---|
| String Engine | Propagation, pertes, dispersion, tension, vibrations et limites mécaniques |
| Excitation Engine | Interactions non linéaires de l'archet, du doigt, du médiator, du marteau ou de l'E-Bow |
| Fingering Engine | Choix de la corde, positions, frettes, transitions et validité du jeu |
| Modal Body Engine | Résonances mécaniques et acoustiques, couplages aux cordes |
| Pickup Engine | Transduction électrique et électronique passive |
| Instrument Engine | Assemblage des cordes, de la caisse, des excitateurs et des contrôles |
| Performance Engine | Articulations, MIDI, nuances, vibrato, doigtés et gestes automatiques |
| Ensemble Engine | Musiciens indépendants, pupitres, divisi, variations individuelles et parallélisme |
| Spatial Engine | Positions, salle, microphones, VibeReverb et mixage stéréo |
| Audio/MIDI I/O | Périphériques, buffers, événements horodatés et préférences |
| Calibration | Justesse, ajustement empirique, stabilité et validation |
| GUI | Édition, presets, undo/redo et monitoring |

Architecture à état explicite : distinguer la définition immuable d'un instrument, ses coefficients préparés, son état de simulation indépendant et les contrôles de performance. Ne pas dupliquer inutilement les coefficients partagés.

## 3. Moteur physique de corde

### STR-01 — Paramètres physiques

Chaque corde possède des paramètres éditables et documentés, exprimés en unités SI dans le moteur (conversion d'unités possible dans l'interface) :

- Longueur vibrante et longueur nominale.
- Diamètre, masse linéique et/ou masse volumique avec géométrie.
- Tension statique et variation dynamique de tension.
- Module de Young, rigidité en flexion, propriétés torsionnelles et paramètres de pertes.
- Matériau : acier, boyau, nylon, synthétique, corde filée et variantes historiques.
- Conditions de terminaison : sillet, chevalet, doigt ou frette.
- Paramètres empiriques identifiés pour l'instrument réel.

Les cordes filées ne doivent pas être assimilées sans justification à des cylindres homogènes : prévoir des propriétés effectives calibrables.

### STR-02 — Guides d'ondes numériques

- Guides d'ondes bidirectionnels et lignes à retard fractionnaire.
- Interpolation fractionnaire de Lagrange ; ordre et domaine de stabilité à déterminer par tests.
- Deux polarisations transversales indépendantes, vibration longitudinale et torsionnelle ; possibilité de couplage physique selon le modèle retenu.
- Rigidité, dispersion et inharmonicité via filtres passe-tout ou réseau dispersif validé.
- Pertes énergétiques dépendantes de la fréquence, réflexion aux terminaisons et amortissement.
- Variation de longueur effective et tension pendant le jeu.
- Mise à jour en temps réel des paramètres physiques sans clic, rupture ni réinitialisation arbitraire de l'état.
- Fonctionnement à fréquence d'échantillonnage variable ; recalcul des coefficients et des délais quand elle change.

Relations physiques de référence initiales pour une corde idéale : vitesse de propagation transverse c = sqrt(T/μ), fréquence fondamentale f = c/(2L), avec T en N, μ en kg/m et L en m. Ces relations servent de point de départ, et non de substitut au modèle dispersif et couplé. L'accordage final doit être mesuré sur le système simulé.

### STR-03 — Conditions aux limites et couplages

- Sillet et chevalet modélisés mécaniquement.
- Contact souple et amortissant avec le doigt, contact avec les frettes pour les instruments concernés.
- Modélisation de la transmission mécanique entre corde, chevalet et caisse de résonance.
- Vibrations sympathiques entre les cordes d'un même instrument, y compris les cordes non excitées directement.
- Pas de couplage direct entre les cordes de musiciens distincts exigé ; leur interaction acoustique se fait par la scène et la réverbération, sauf future extension.
- Les terminaisons doivent conserver la cohérence des unités, impédances et conventions de signe.

### STR-04 — Stabilité

- Contrôle de passivité énergétique pour les parties passives ; tenir compte séparément de la puissance injectée par les excitateurs actifs.
- Solveur numérique itératif borné en nombre d'itérations pour les interactions non linéaires lorsque pertinent.
- Méthode de repli stable et bornée si le solveur ne converge pas ; instrumentation des échecs.
- Aucun NaN, Inf, emballement ou accumulation DC non physique.
- Transitions de coefficients et de fréquence sans discontinuité sonore.
- Les algorithmes et leurs paramètres doivent avoir des plages physiques documentées.

## 4. Excitations et gestes instrumentaux

### 4.1 EXC-B — Cordes frottées

Le modèle est basé sur la dynamique de la corde et le frottement non linéaire archet–corde, permettant l'apparition naturelle du mouvement de Helmholtz et des transitions adhérence/glissement.

Contrôles :
- Pression/force normale, vitesse (signée), position longitudinale et inclinaison de l'archet.
- Largeur de contact et élasticité des crins.
- Flexibilité de la baguette.
- Profils de colophane/frottement sélectionnables.
- Longueur utile, position courante et inversions de direction de l'archet.
- Gestes automatiques poussé/tiré, pression et vitesse cohérentes avec la nuance.

Le modèle doit permettre des attaques transitoires plausibles ainsi que grincements, décrochages ou autres effets de mauvaise technique lorsque les réglages l'induisent, sans déstabiliser le calcul. Ne pas imposer artificiellement un spectre harmonique fixe.

Articulations obligatoires : legato, legato sur une même corde (par changement de doigt/position), legato avec changement de corde, staccato, pizzicato, tremolo, sul ponticello, sul tasto, col legno, harmoniques naturelles et artificielles, doubles cordes, sourdine, vibrato et glissando. Prévoir des transitions continues entre jeu ordinaire, sul tasto et sul ponticello.

### 4.2 EXC-P — Cordes pincées

- Interaction mécanique corde–doigt, corde–ongle et corde–médiator, avec profils différenciés.
- Position du contact, force de pincement, dureté, souplesse, amortissement et relâchement.
- Gestion du médiator et de l'ongle ; bruit de contact et de déplacement des doigts issu du modèle ou d'une excitation procédurale physiquement calibrée.
- Frettes et doigtés réalistes, accordages alternatifs.
- Hammer-on, pull-off, slides, bends, glissés et étouffement progressif par la main.
- Pizzicato disponible également pour les instruments normalement frottés.
- Continuité de l'énergie de la corde lors de transitions ne nécessitant pas de réexcitation.

### 4.3 EXC-H — Cordes frappées

- Interaction non linéaire marteau–corde et déformation du feutre, force de contact et rebond.
- Position de frappe et paramètres de masse, dureté et amortissement.
- Groupes de deux ou trois cordes de piano légèrement désaccordées selon le registre.
- Étouffoirs et pédales du piano : forte/sustain, sostenuto et una corda (comportement adapté à l'instrument).
- Résonances sympathiques, notamment en pédale forte.
- Gestion des instruments historiques et des autres cordes frappées.

### 4.4 EXC-E — Excitation électromagnétique

- Prévoir l'E-Bow comme type d'excitation à stimulation continue de la vibration.
- Définir un modèle stable et mesurable ainsi que ses paramètres de position et d'énergie injectée.
- Pas de plusieurs excitateurs indépendants actifs simultanément sur une même corde. Les interactions de doigté, terminaison et amortissement restent compatibles avec l'excitateur principal.

## 5. Caisse de résonance et résonateurs modaux

### BODY-01 — Modélisation

- Réseau de résonateurs modaux propre à chaque instrument, et donc chaque musicien.
- Édition individuelle des fréquences, amplitudes/coefficients de couplage et amortissements.
- Modes permettant de représenter les résonances de structures et de l'air de la caisse.
- Plusieurs points de couplage mécanique des cordes avec la caisse et chevalet.
- Couplage dans les deux sens lorsque nécessaire pour produire les résonances sympathiques et la rétroaction physique.
- Prise en compte des dimensions et matériaux de la caisse avec recalcul automatique des modes à partir d'une approximation physique documentée, ou d'une calibration empirique. Une simulation éléments finis complète n'est pas exigée.
- Sourdine : modification du couplage, des pertes et/ou des modes en fonction du modèle.
- Pas de directivité des instruments selon la fréquence.

### BODY-02 — Importation et calibration

- Import de réponses impulsionnelles pour extraction automatique des paramètres modaux.
- Documenter les hypothèses, limites de l'identification, bruit de mesure, choix du nombre de modes et précision des résultats.
- Possibilité de calibrer empiriquement la richesse harmonique et les pertes à partir de mesures réelles autorisées.
- L'import de réponses impulsionnelles sert à identifier les modes ; le moteur de caisse reste modal et ne doit pas imposer la convolution temps réel comme méthode de synthèse.
- Les données d'entrée acceptées et leurs formats sont à spécifier avant l'implémentation.

## 6. Guitares et basses électriques

- Transduction dépendant de la position des micros le long de la corde.
- Micros électromagnétiques simple bobinage, humbuckers et micros piézoélectriques.
- Paramètres de position, sélection et niveau des micros, volume et tonalité de l'instrument.
- Modélisation du comportement électrique des micros et de l'électronique lorsque justifiée.
- Basses frettées et fretless.
- Signal électrique brut en sortie du modèle de l'instrument ; aucun amplificateur, cabinet ou effet de distorsion imposé.
- Pas de rétroaction magnétique des micros sur les vibrations de corde.
- Possibilité de placer le signal électrique dans le mixage spatial/stéréo global, sans supposer qu'il provient d'une caisse acoustique.

## 7. Doigtés, polyphonie et gestion des notes

- Affectation automatique des notes aux cordes et choix automatique du doigté.
- Possibilité d'imposer une corde, une position de jeu ou un doigté ; positions sélectionnables par keyswitchs.
- Gestion des changements de position, du doigt glissant, de l'élasticité du contact et de la longueur effective vibrante.
- Conserver la vibration pour le legato sur la même corde. Pendant un changement de corde, coordonner relâchement et nouvelle excitation.
- Respecter les limites polyphoniques et les possibilités de jeu de chaque instrument.
- Ne pas créer de voix polyphoniques indépendantes sur une même corde pour jouer plusieurs notes simultanées ; les harmoniques et transitions légitimes sont des phénomènes de la corde existante.
- Ne pas privilégier automatiquement la dernière note jouée lors d'un conflit. Le moteur doit appliquer une politique physique documentée ; le choix exact entre ignorer, réaffecter ou différer une note non réalisable reste à valider.
- Maintenir les vibrations résiduelles après Note Off selon les pertes et étouffements physiques.
- Temps de relâchement du doigt indépendant du relâchement MIDI.
- Clavier virtuel soumis aux mêmes règles de jeu que le MIDI externe.

## 8. MIDI et performance

### MIDI-01 — Interface

- MIDI classique, fonctionnement en temps réel avec faible latence.
- Sélection d'un seul périphérique MIDI externe à la fois.
- MIDI Learn et affectations personnalisables.
- Keyswitchs personnalisables pour articulations et positions/doigtés ; éviter qu'ils produisent des notes audibles.
- Note On/Off, vélocité, modulation, contrôleurs et pédales selon les instruments.
- Pitch bend pour les instruments/gestes compatibles ; mapping exact à finaliser.
- Pas de MPE ni d'aftertouch.
- Persistance des préférences MIDI.

### MIDI-02 — Expression

- Vélocité : contrôle prioritaire de l'attaque pour les cordes frottées et de l'énergie du pincement/frappe pour les autres.
- Modwheel (CC1) : crescendo/decrescendo et nuances continues sur les notes tenues, par modification cohérente du geste physique plutôt que par simple gain.
- Automatisation du geste d'archet adaptée à un clavier MIDI standard.
- Vibrato automatique ou manuel au choix : délai de démarrage, profondeur/intensité et vitesse réglables, évolution progressive après l'attaque.
- Prévoir les styles d'interprétation baroque, classique, romantique, contemporain qui modifient les gestes et l'humanisation.
- Choix et persistance des mappings du vibrato manuel, de l'expression, des pédales et des transitions d'articulations ; ne pas superposer plusieurs commandes incompatibles par défaut.

## 9. Diapason, tempéraments et calibration

- Choix du diapason et du tempérament ; reprise des concepts de VibeOrgan si compatibles (code et formats à inspecter).
- Import Scala .scl et .kbm, y compris le mapping clavier associé.
- Accordages alternatifs, désaccordage individuel de chaque corde en cents, accordage étiré pour le piano et unisons légèrement désaccordés.
- Calcul automatique de tension et calibration de la fréquence cible pour la corde réelle simulée ; éviter les combinaisons contraintes irréalisables ou dangereuses pour le modèle.
- Ajustement automatique des paramètres empiriques à partir de mesures réelles pour la richesse harmonique.
- Ajustement de la justesse des musiciens selon les autres musiciens ; distinguer tempérament nominal, intonation expressive et variations individuelles.
- Objectif de précision : erreur absolue strictement inférieure à 1 cent pour les notes calibrées stables sans vibrato, dispersion intentionnelle ni désaccordage volontaire. Mesurer la fondamentale à partir du signal, pas seulement la valeur théorique.
- Calcul pour l'ensemble des notes réalisables de chaque instrument, fréquences d'échantillonnage et niveaux de qualité officiellement supportés.
- Recalcul en dehors du callback audio lorsque coûteux ; application des résultats sans clic.

## 10. Ensembles orchestraux

### ENS-01 — Structure et simulation

L'application initiale charge un ensemble actif à la fois, lequel peut contenir plusieurs pupitres, types d'instruments et musiciens. La formulation « un seul ensemble » ne fixe pas définitivement le routage MIDI par canal : celui-ci doit être clarifié avant le développement de l'interface de routing.

- Chaque musicien possède sa propre simulation de cordes, sa caisse de résonance et son état de jeu, avec coefficients immuables partageables.
- Configuration libre des effectifs et paramètres individuels.
- Gestion du divisi sans multiplier automatiquement les musiciens.
- Profils de musiciens prédéfinis et personnalisables ; différences de technique uniquement, sans modèle de fatigue.
- Variations de diapason/intonation, vibrato, attaque, synchronisation, pression/vitesse/position d'archet, intensité, et caractéristiques des cordes.
- Variations aléatoires temporellement corrélées plutôt qu'un tirage indépendant à chaque échantillon.
- Modes déterministes reproductibles via une graine, ou variations renouvelées.
- Niveau global d'humanisation ajustable ; réglage global de synchronisation avec un chef d'orchestre virtuel.
- Synchronisation de pupitres, divisi et transitions de jeu respectant les différences individuelles.
- L'effet d'ensemble découle des simulations indépendantes ; pas de simple chorus comme substitut.

### ENS-02 — Exemples et placement

Ensemble symphonique de référence pour les benchmarks et les presets :

| Pupitre | Effectif |
|---|---:|
| Premiers violons | 16 |
| Seconds violons | 10 |
| Altos | 10 |
| Violoncelles | 6 |
| Contrebasses | 4 |
| Total | 46 |

Prévoir aussi soliste, duo, quatuor, orchestre de chambre et ensemble personnalisable.

- Positions 3D (x, y, z) des musiciens et microphones.
- Dispositions orchestrales prédéfinies et personnalisables, génération en rangées ou arcs de cercle, groupement par pupitre de deux musiciens.
- Ajustement manuel individuel et des hauteurs.
- Visualisation 2D interactive avec dimensions de salle, représentation de l'axe vertical par champs éditables.
- Pas de création de placement automatique à partir de l'encombrement physique individuel.
- Le nombre de 46 musiciens est un scénario de référence ; aucun objectif temps réel chiffré ne peut être garanti sur une machine non spécifiée.

## 11. Salle, VibeReverb et microphones

### SPA-01 — Intégration de VibeReverb

- Réutiliser VibeReverb, nouvelle version de VibeVerb disponible sur l'ordinateur du concepteur.
- Mutualiser le calcul de la réverbération tardive dans un FDN commun pour l'ensemble actif.
- Préserver les trajets directs, distances, délais et contributions spatiales précoces nécessaires pour distinguer les musiciens.
- Mettre à jour la scène sans ruptures lors des changements de placement.
- Intégrer le modèle de salle et ses dimensions dans la visualisation.
- Définir une interface/adaptateur découplant le moteur instrumental du code de VibeReverb.
- Inspecter d'abord ses sources, ses licences, le nombre d'entrées/sorties, ses formats de presets et ses capacités de traitement partagé. Ne pas inventer d'API ni supposer la compatibilité avec VibeVerb.
- Si VibeReverb ne permet pas directement les topologies microphoniques demandées, adapter son architecture à partir de son vrai code ; ne pas créer un FDN indépendant par musicien.

### SPA-02 — Microphones et mixage

- Positions et orientations librement modifiables en 3D.
- Configurations prédéfinies : ORTF, NOS, Decca Tree, XY, AB, Blumlein et Mid-Side (la sortie décodée reste stéréo).
- Nombre arbitraire de microphones d'appoint, dans les limites des ressources disponibles.
- Directivités : omni, cardioïde, hypercardioïde et figure en huit.
- Chaque microphone dispose d'un gain, d'un panoramique et d'un délai réglables.
- Configurations éditables et enregistrables en JSON.
- Mixage stéréo à partir des microphones, avec gestion des niveaux et décodages appropriés aux techniques utilisées.
- Lignes à retard cohérentes entre chemins, compensation des délais de traitement numérique sans supprimer les délais acoustiques intentionnels.
- Affichage 2D des positions, orientations, dimensions de salle, pupitres et microphones ; coordonnées z éditables.
- Les instruments sont considérés sans directivité acoustique propre ; la directivité des microphones doit s'appliquer avec le placement relatif.

## 12. Moteur audio, temps réel et performances

### RT-01 — Environnement

- Python, NumPy et Numba ; noyaux DSP compilés JIT en mode nopython autant que possible.
- Calculs et états DSP en double précision (float64). Les conversions éventuellement requises à la frontière du périphérique ne doivent pas réduire la précision interne.
- PortAudio via sounddevice, sélection du périphérique de sortie audio, fréquence d'échantillonnage et taille de buffer.
- Tailles de buffer sélectionnables de 32 à 2048 échantillons, sous réserve de compatibilité native du pilote.
- Support de fréquences d'échantillonnage variables. 44,1 et 48 kHz sont des fréquences proposées pour les premiers tests, avec 96 kHz pour extension de couverture.
- Préférences audio et MIDI persistées.
- Priorité à la faible latence. Mesurer les latences mesurables au lieu d'imposer une valeur sans matériel de référence.

### RT-02 — Contrat du callback audio

- Pas d'allocation mémoire évitable, de chargement de fichiers, d'extraction de modes, de compilation JIT ou de calculs préparatoires lourds en callback.
- Initialiser et préchauffer les kernels avant le démarrage du flux.
- Préallouer états, buffers et files d'événements ; ne pas bloquer sur le thread GUI.
- Transmettre événements MIDI et changements de paramètres par un mécanisme borné et thread-safe ; traitement à la position temporelle de l'événement lorsque disponible.
- Instantanés/coefficient buffers préparés hors audio thread, puis échange sécurisé et transition lissée.
- Mélange et réductions parallèles déterministes dans le mode reproductible.
- Gérer xruns, déconnexion de périphérique, erreurs et changement de configuration sans blocage ou crash.
- Mesurer la latence induite par les filtres de suréchantillonnage et compenser les différences de délai des chemins lorsque nécessaire.
- Aucune utilisation de SIMD explicite dans la version initiale ; optimisations automatiques du compilateur acceptables.

### RT-03 — Parallélisation et gestion de charge

- Exploiter plusieurs cœurs à l'aide d'un pool permanent, avec nombre de cœurs configurable.
- Répartir les tâches principalement par instrument/musicien, ou par groupes d'instruments suffisamment volumineux ; éviter les micro-tâches par échantillon ou les synchronisations excessives.
- Mutualiser les coefficients et paramètres constants de presets identiques sans partager les états physiques des musiciens.
- Adapter la complexité modale des caisses lorsque nécessaire.
- Suréchantillonnage adaptatif, notamment pour les interactions non linéaires et les cordes peu audibles/éloignées.
- Prévoir l'arrêt/sommeil d'une simulation lorsque son énergie est négligeable, sauf si un couplage sympathique actif exige qu'elle reste réveillée. Un état au repos doit pouvoir être réveillé par une excitation indirecte ; vérifier les seuils et transitions.
- Budget CPU configurable et adaptation de qualité progressive et stable, avec hystérésis pour éviter des basculements répétés.
- Les réductions de qualité doivent préserver la stabilité, la justesse et limiter les artefacts.
- Afficher charge CPU (mesure du temps DSP rapporté au budget audio, distincte de l'usage système), latence et nombre de cordes actives. Les xruns sont un indicateur supplémentaire recommandé.
- Les benchmarks détaillés sont réalisés hors de l'interface : pas d'outil de profilage DSP intégré demandé.

### RT-04 — Niveaux de qualité

Quatre profils prédéfinis sont validés ; leurs valeurs numériques ci-dessous constituent des cibles initiales à ajuster aux tests.

| Profil | Suréchantillonnage maximal indicatif | Modes actifs | Solveur | Adaptation CPU |
|---|---:|---|---|---|
| Eco | 1× | Réduits | Tolérance large | Oui |
| Normal | 2× | Moyens | Tolérance moyenne | Oui |
| High | 4× | Élevés | Tolérance fine | Oui |
| Ultra | 8× | Complets | Tolérance très fine | Facultative |

- Pas d'éditeur avancé de chaque paramètre des profils.
- Autoriser séparément la désactivation de la torsion, vibration longitudinale et vibration sympathique.
- Définir formellement les tolérances, limites d'itérations, nombres de modes, filtres antirepliement et transitions de facteur d'oversampling.
- Vérifier que le changement de facteur n'introduit ni changement de hauteur ni discontinuité de phase/énergie perceptible.
- Les profils de qualité et le budget CPU doivent être sauvegardables dans les préférences et/ou la configuration de performance.

## 13. Interface graphique

### UI-01 — Principes

- Tkinter, interface entièrement en anglais.
- Esthétique marron foncé et beige inspirée du bois des instruments, monochromie chaude, contrastes lisibles.
- Maquette indicative : fond brun #30251d, panneaux #443329, accent #bf9163, texte beige #eedac1, oscilloscope intégré sombre. Les couleurs exactes ne sont pas figées.
- Organisation en onglets : Strings, Bodies, Instruments, Ensemble, Microphones, Performance.
- Interface utilisable en 800 × 600, sans recouvrement ni commandes inaccessibles, avec zoom d'interface.
- Contrôles compacts adaptés au paramètre (curseurs, potentiomètres, champs numériques, listes), sans imposer exclusivement des curseurs horizontaux.
- Undo/Redo dans tous les éditeurs ; les modifications des paramètres et opérations structurelles sont annulables.
- Afficher unités, limites et signification des paramètres ; valider les entrées, erreurs et fichiers invalides.
- L'interface ne possède pas le moteur audio ; mise à jour des graphiques et indicateurs à fréquence limitée.

### UI-02 — Éditeurs

| Éditeur | Fonctions principales |
|---|---|
| String Editor | Matériau, dimensions, tension, paramètres d'onde, calibration et aperçu de corde |
| Body Editor | Dimensions, matériaux, points de couplage, liste des modes, import IR |
| Instrument Editor | Types et nombre de cordes, accordages, caisse, excitateurs, frettes, micros électriques |
| Ensemble Editor | Musiciens, pupitres, divisi, variations, positions et dispositions |
| Microphone Editor | Configurations, orientations, hauteurs, directivités, gain, panoramique et délai |
| Performance Editor | MIDI Learn, keyswitchs, articulations, vibrato, expression, profils qualité et humanisation |

L'application unifiée doit permettre de créer, ouvrir, enregistrer et modifier les presets compatibles sans nécessiter d'autre application.

### UI-03 — Monitoring et représentation

- Clavier virtuel jouable, retour visuel des notes reçues.
- Représentation statique des cordes, des frettes et éventuellement positions de jeu ; pas d'animation des vibrations.
- Oscilloscope intégré et visible dans l'interface, indépendant de son rafraîchissement ; pas de fenêtre détachable.
- Affichage du comportement de la simulation et des indicateurs de charge sans bloquer l'audio.
- Visualisation 2D de la salle et des positions, champs numériques pour les coordonnées 3D.
- Preferences : sélection des périphériques, buffer, fréquence d'échantillonnage, nombre de threads, qualité, zoom et mappings MIDI.

## 14. Formats de fichiers et persistance

Les cinq extensions suivantes sont validées. Une extension pour les microphones est proposée afin de satisfaire leur sauvegarde JSON indépendante.

| Extension | Objet |
|---|---|
| .string.json | Modèle, propriétés d'une corde et calibration |
| .body.json | Caisse, modes, points de couplage |
| .instrument.json | Instrument, cordes, caisse, excitation et règles de jeu |
| .ensemble.json | Ensemble actif, musiciens, pupitres, divisi et scène |
| .performance.json | Contrôles MIDI, articulations, réglages d'interprétation |
| .microphones.json (proposée) | Disposition et réglages d'un réseau de microphones |

### 14.1 Contrat de format proposé

Avant la création du premier preset, établir et versionner les schémas JSON. Utiliser des noms de clés anglais, des unités explicites, des valeurs finies et des références résolues sans chemin absolu spécifique à une machine.

Champs transversaux proposés : schema_version (entier), type (chaîne), id (identifiant stable), name, description. Les versions applicatives et versions de schéma sont indépendantes.

- Références entre presets par identifiants stables et/ou chemins relatifs documentés ; validation des dépendances manquantes et cycles.
- Choisir une stratégie d'assemblage portable pour les instruments et ensembles afin qu'ils puissent être partagés avec leurs dépendances.
- Séparer l'état physique temps réel (buffers internes non persistés par défaut) du preset et des préférences.
- Distinguer magnitude linéaire et dB, degrés et radians, Hz et cents, secondes et millisecondes.
- Sérialisation déterministe, validation de types et de plages ; ne pas ignorer silencieusement les champs obligatoires invalides.
- Écriture atomique et récupération d'erreurs ; migrations explicites lors des changements de schéma.
- Les coefficients compilés/cachés peuvent être régénérés pour la fréquence et la qualité courantes.
- Les préférences audio et MIDI se sauvegardent dans le dossier utilisateur adapté à chaque OS ; nom et schéma exacts à définir.
- Les presets distribués et dépendances nécessaires doivent être utilisables sur chaque OS cible.

### 14.2 Contenu minimal des objets (structure logique, non schéma définitif)

- **String** : matériau, longueur, diamètre, masse, tension, paramètres de rigidité/dispersion/pertes, paramètres torsionnels/longitudinaux/transversaux, réglages de calibration, limites.
- **Body** : géométrie, matériaux, modes (fréquences, amortissements et couplages), points de couplage, métadonnées de calibration.
- **Instrument** : références de cordes et caisse, accordage, règles de doigté, types d'excitation supportés, frettes, paramètres des micros électriques, profils de jeu.
- **Ensemble** : références d'instruments, musiciens avec état initial distinct, pupitres, positions 3D, réglages d'humanisation, graine éventuelle, divisi, salle et référence à la configuration microphonique.
- **Performance** : affectations MIDI, keyswitchs, doigtés imposés, articulations, vibrato, expression, profils automatiques et qualité.
- **Microphones** : type de configuration, positions, orientations, directivités, gains, panoramiques, délais et règle de mixage/décodage stéréo.

## 15. Bibliothèque d'instruments

La bibliothèque initiale doit inclure, à terme dans le périmètre défini :

| Famille | Presets prioritaires |
|---|---|
| Cordes frottées | Violon, alto, violoncelle, contrebasse |
| Guitares acoustiques | Classique, folk, 12 cordes |
| Cordes pincées | Harpe, luth, clavecin, mandoline |
| Instruments électriques | Guitare électrique, basse électrique, basse fretless |
| Cordes frappées | Piano à queue, piano droit, tympanon |
| Ensembles | Quatuor, orchestre de chambre, orchestre symphonique 16/10/10/6/4 |

- Plusieurs variantes par instrument, avec matériaux de cordes, caisses, calibrations et techniques distinctes ; variantes historiques notamment en boyau.
- Presets d'excitation, de corps, de matériaux, de tempéraments, de positions, de microphones, de profils de jeu et de musiciens.
- Les instruments de référence doivent être calibrés, validés et clairement identifiés. Ne pas produire de nombreux presets avant validation des mécanismes communs.
- Ne pas distribuer de mesures, réponses impulsionnelles, données ou presets externes sans autorisation et licence compatible.

## 16. Organisation du dépôt

Structure proposée, à adapter si un dépôt existant l'impose.

```text
VibeStrings/
├── python/
│   ├── dsp/
│   ├── exciters/
│   ├── resonators/
│   ├── instruments/
│   ├── ensemble/
│   ├── acoustics/
│   ├── midi/
│   ├── audio/
│   ├── calibration/
│   └── gui/
├── cpp/
├── presets/
│   ├── strings/
│   ├── bodies/
│   ├── instruments/
│   ├── ensembles/
│   ├── microphones/
│   └── performances/
├── schemas/
├── tests/
├── benchmarks/
├── docs/
├── LICENSE
└── README.md
```

- Code, identifiants, commentaires, messages d'interface et documentation technique entièrement en anglais.
- Factorisation des algorithmes et isolation stricte de l'interface, des périphériques, des formats et du DSP.
- Limiter les dépendances externes, les documenter et préciser les versions testées. Évaluer les dépendances pour MIDI, Scala, identification modale et support multiplateforme plutôt que les multiplier sans contrôle.
- Architecture préparée pour le portage C++ : tableaux de données typés, état explicite, coefficients préparés, limites de mémoire, interfaces stables et tests partagés.
- Documentation des équations physiques, conventions, unités, hypothèses, paramètres numériques et limites.
- Instructions de compilation, installation, lancement et tests pour Linux, Windows et macOS.

## 17. Portage C++ / iPlug2

Le Python/Numba sert de référence fonctionnelle et numérique. Après validation, créer une implémentation C++ du moteur, avec les mêmes comportements, formats et presets, sans dépendance d'exécution à Python pour les binaires livrés.

- C++ autonome, séparation DSP – UI – MIDI – audio ; réutilisation des algorithmes et des schémas, sans dépendance inutile.
- iPlug2 pour les formats VST3, CLAP et standalone.
- Sortie stéréo ; paramètres et état sauvegardables par l'hôte.
- MIDI classique, événements horodatés, latence déclarée à l'hôte conformément au moteur réel.
- Préserver les coefficients calculés et la précision double ; éviter allocations et blocages sur le thread audio de l'hôte.
- Tests comparatifs Python/C++ des délais, accordages, énergie, spectres et réponses transitoires avec tolérances documentées.
- Valider les presets sur les deux moteurs, le chargement d'état dans le DAW et les changements de sample rate/buffer.
- Respecter les contraintes de packaging et licences iPlug2, VST3, CLAP et des bibliothèques liées. La compatibilité de distribution GPL-3.0 doit être vérifiée pour les versions choisies.
- Nouvelle interface plugin visuellement cohérente avec l'éditeur Python, adaptée aux contraintes de l'hôte.

## 18. Recherche scientifique, propriété intellectuelle et licence

**Étape obligatoire avant implémentation des algorithmes concernés.**

- Privilégier des techniques documentées par des publications scientifiques publiques, avec citations des auteurs, titres, dates et versions.
- Étudier notamment : guides d'ondes numériques, filtres de dispersion, frottement archet/corde et mouvement de Helmholtz, torsion, modèles de contact du doigt et du marteau, synthèse modale, couplages passifs, transduction de micros et méthodes d'intégration numérique.
- Pour chaque algorithme retenu, rechercher les brevets pertinents et leur statut dans les juridictions cibles ; consigner les références, incertitudes, territoires et décision d'implémentation.
- Vérifier les licences des dépendances, du code réutilisé (y compris VibeReverb/VibeOrgan) et des données acoustiques.
- Un article public ou une publication de brevet n'établit pas à lui seul la liberté d'exploitation. La distribution open source n'élimine pas automatiquement les risques liés aux brevets. En cas de doute significatif, faire valider le choix par une personne qualifiée ou choisir une autre méthode documentée.
- Ne pas prétendre qu'une technique est libre de brevet sans justification vérifiée.
- Distribution prévue sous GPL-3.0 ; le choix exact entre GPL-3.0-only ou GPL-3.0-or-later reste à confirmer avant l'ajout du texte de licence.

Les vérifications juridiques et recherches documentaires n'ont pas encore été réalisées dans le cadre du présent cahier des charges, qui ne constitue pas un avis juridique.

## 19. Validation, non-régression et benchmarks

Les tests font partie du développement dès la première étape et doivent être exécutables sans interface graphique ni périphérique audio réel pour les tests DSP. Les signaux de validation doivent être des entrées/mesures de test non musicales, des excitations isolées ou des données acoustiques autorisées ; aucune composition musicale n'est requise pour valider le moteur.

### 19.1 Tests physiques et numériques

| ID | Test | Critère |
|---|---|---|
| T01 | Corde idéale, propagation/réflexion | Concordance avec les valeurs analytiques de référence |
| T02 | Justesse | Erreur < 1 cent après calibration en régime stable, sur toutes les notes réalisables |
| T03 | Dispersion | Évolution des partiels cohérente avec les paramètres physiques/calibration, tolérances documentées |
| T04 | Pertes et décroissance | Atténuation mesurée conforme aux cibles, sans croissance passive |
| T05 | Stabilité | Aucun NaN/Inf, emballement ou crash sur tests nominaux, limites et stress |
| T06 | Archet | Régimes d'adhérence/glissement et mouvement de Helmholtz plausibles, transition stable entre régimes |
| T07 | Pincement/hammer | Contact, attaque et relâchement cohérents avec les paramètres, sans énergie parasite non justifiée |
| T08 | Cordes sympathiques | Corde passive réagit à une excitation couplée, puis décroît physiquement |
| T09 | Caisse | Fréquences de résonance et décroissances modales conformes à la définition/calibration |
| T10 | Calibrage de l'IR | Extraction des modes testée d'abord sur des réponses synthétiques à paramètres connus, puis mesures autorisées |
| T11 | Legato et transitions | Conservation de l'état attendu ; absence de clics non physiques |
| T12 | Taille de buffer | Résultat indépendant du découpage à états et événements identiques, selon tolérance numérique |
| T13 | Sample rate/oversampling | Hauteur et cohérence temporelle préservées, énergie stable, dégradation spectrale mesurée |
| T14 | Qualité adaptative / sommeil | Transitions stables, réveil sympathique valide, économie CPU mesurée |
| T15 | Intonation, Scala | Vérification des fréquences cibles, accordages alternatifs, stretch et désaccordages |
| T16 | Micros électriques | Réponse à la position, sélecteur volume/tonalité, distinction des modèles et absence de feedback magnétique |

### 19.2 Tests fonctionnels

- MIDI Learn, CC1, keyswitchs, pédales, notes simultanées, note-off, conflits physiques et choix de doigtés.
- Tous les types d'articulations et passages continus ; vérification de leur action sur les paramètres physiques.
- Sélection des périphériques, latence, sauvegarde des préférences, changement de buffer/sample rate, gestion des erreurs.
- Presets JSON : lecture/écriture aller-retour, versions, références, entrées incorrectes, dépendances manquantes.
- Reproductibilité avec graine fixe ; différences individuelles quand l'humanisation est active.
- Édition indépendante des musiciens, chargement d'ensembles, divisi et synchronisation.
- Placements 3D, projection 2D, délais et niveaux relatifs des microphones, décodages stéréo.
- Undo/Redo de chaque éditeur ; interface en 800 × 600 aux niveaux de zoom supportés.
- Pilotage sur Windows, Linux et macOS (voir matrice des environnements effectivement testés).
- Pour C++, conformité croisée avec le moteur Python, et tests plugin/standalone dans les hôtes et OS pris en charge.

### 19.3 Benchmarks

Tester au minimum soliste, quatuor, un pupitre de 16 violons et ensemble symphonique de 46 musiciens, sur les quatre profils de qualité, avec et sans VibeReverb si disponible. Mesurer aussi des scénarios de résonance sympathique, attaques simultanées, changements de paramètres et transitions de qualité.

- Machine, OS, fréquence CPU, nombre de threads, versions logicielles, sample rate, buffer et preset consignés.
- Temps moyen, p95/p99 et maximum de traitement par bloc ; part du budget audio consommée.
- Budget théorique du bloc en secondes : N / Fs (N échantillons, Fs en Hz).
- Nombre de dépassements de deadline/xruns et latence mesurée de bout en bout quand possible.
- Consommation mémoire, nombre de cordes actives, coût incrémental par musicien et accélération par parallélisme.
- Coûts des étapes corde, excitateurs, corps, spatialisation et VibeReverb dans des benchmarks dédiés, non dans l'interface.
- Éviter les régressions non justifiées ; conserver les mesures de référence dans le dépôt et comparer à chaque changement significatif.
- Ne pas présenter l'objectif d'un orchestre temps réel comme atteint tant que la machine de référence et les mesures ne l'établissent pas.

Des seuils chiffrés supplémentaires (borne d'artefacts audibles, cibles CPU, p99, latence) sont à fixer après mesure sur la machine cible. Aucun chiffre non mesuré ne doit être considéré comme un résultat acquis.

## 20. Plan de développement validé

| Étape | Travail | Condition de passage principale |
|---|---|---|
| 0 | Recherche documentaire, choix méthodologiques, licences/brevets et inventaire VibeReverb | Modèles candidats documentés, risques identifiés, interfaces à définir |
| 1 | Guide d'ondes, modèle physique de corde, terminaison, calibration de base | Propagation, pertes, stabilité et accordage vérifiés |
| 2 | Excitation par pincement, contact et articulation de base | Attaques et décroissances contrôlables et stables |
| 3 | Résonateurs modaux, chevalet et couplage mécanique | Modes et résonances sympathiques mesurés |
| 4 | Archet, torsion et solveur de frottement | Régimes physiques et transitions validés |
| 5 | Excitation par marteau, piano ; extension électrique et E-Bow | Contacts et transduction fonctionnels |
| 6 | Doigtés et articulations, modèle de performance | Jeu physiquement réalisable, legato continu |
| 7 | Éditeurs graphiques, schémas JSON et presets | Aller-retour des fichiers, interface utilisable |
| 8 | MIDI, MIDI Learn, clavier virtuel, expression | Faible latence mesurée et contrôles cohérents |
| 9 | Ensembles, parallélisme et profils de qualité | Musiciens indépendants, benchmarks et adaptation stables |
| 10 | Intégration VibeReverb, salle, microphones | Scène stéréo, FDN commun, placements validés |
| 11 | Calibration finale, optimisation et documentation | Non-régression complète, presets validés et résultats mesurés |
| 12 | Portage C++ et iPlug2 | Parité fonctionnelle et numérique, formats plugin/standalone testés |

Les étapes peuvent se chevaucher pour les tâches indépendantes, mais ne pas construire les instruments complets avant que le moteur de corde commun ait passé ses validations de base. Les tests, la documentation technique et la calibration commencent dès l'étape 1 et se poursuivent pendant le développement.

## 21. Critères d'acceptation globaux

- [ ] Moteur physique commun fonctionnel avec guides d'ondes, double précision et sample rate variable.
- [ ] Modèles transversaux (deux directions), longitudinaux, torsionnels et couplages validés.
- [ ] Excitations archet, pincement, marteau et E-Bow ; articulations décrites au §4.
- [ ] Caisses modales indépendantes et vibrations sympathiques.
- [ ] Calibration sous 1 cent dans les conditions définies au §9.
- [ ] Modes et paramètres physiques calibrables à partir de mesures autorisées.
- [ ] Accordages, tempéraments, Scala, doigtés et limites polyphoniques.
- [ ] Contrôle MIDI classique, CC1, MIDI Learn et keyswitchs personnalisables.
- [ ] Interface anglaise Tkinter, marron/beige, zoom, éditeurs, clavier, oscilloscope et Undo/Redo.
- [ ] Formats JSON documentés et presets d'instruments.
- [ ] Ensembles 3D et visualisation 2D, musiciens indépendants, profils et humanisation.
- [ ] Gestion du divisi, dispositions personnalisables, exemple 46 musiciens.
- [ ] VibeReverb intégré avec FDN tardif commun, microphones et mixage stéréo.
- [ ] Quatre profils de qualité, suréchantillonnage adaptatif, pool permanent et gestion de charge.
- [ ] Mesures CPU/latence, tests automatiques et documentation technique en anglais.
- [ ] Distribution conforme aux choix de licence et dépendances vérifiés.
- [ ] Portage futur C++ et formats iPlug2 vérifiés une fois cette phase réalisée.

Ces critères décrivent des objectifs de réalisation, et non des fonctions déjà implémentées.

## 22. Décisions restant ouvertes et risques

| Sujet | État / action requise |
|---|---|
| Sources VibeReverb | Non disponibles lors de la rédaction. Demander le dépôt/localiser la version réelle avant intégration. |
| Tempéraments VibeOrgan | Vérifier les formats/code existants et la possibilité de les réutiliser. |
| Brevets et licences | Faire les recherches requises, notamment pour les algorithmes de friction, de dispersion, de synthèse modale et de réverbération. |
| Routage MIDI | Un ensemble actif et un périphérique externe sont validés ; préciser canal unique ou canaux individuels par pupitre, zones et affectations. |
| Notes physiquement impossibles | Pas de priorité automatique à la dernière note ; définir la politique de conflit exacte. |
| Quantification des performances | Machine cible, fréquence d'échantillonnage, buffer et objectif de latence à définir, puis mesurer notamment à 46 musiciens. |
| Algorithmes détaillés | Ordre de Lagrange, lois de contact, solveurs, filtres, couplages passifs et domaines de validité à documenter après recherche. |
| Calibration empirique | Définir les formats hors CSV, conditions de mesure, jeux de données autorisés et fonctions objectives. |
| Profils de qualité | Les quatre niveaux sont validés ; seuils, facteurs et valeurs précises à benchmarker. |
| Schémas JSON | Extensions initiales validées ; extension microphonique proposée, champs exacts et dépendances à figer. |
| Licence | GPL-3.0 validée ; préciser only/or-later et vérifier la compatibilité des dépendances avec la distribution. |
| Périmètre de la première livraison | Le plan total décrit la cible ; définir les jalons de sortie publique et les instruments inclus dans chaque jalon, sans reporter indéfiniment la validation du socle. |

## 23. Consignes pour les agents de développement

Ce document est la référence fonctionnelle du projet. Les points ouverts ne doivent pas être transformés silencieusement en choix définitifs.

1. Lire le dépôt, ses AGENTS.md et sa documentation avant toute modification.
2. Respecter les exigences validées et demander une clarification si une décision structurante reste ambiguë.
3. Développer par étapes vérifiables ; documenter les équations, hypothèses et références.
4. Ajouter des tests de non-régression pour chaque fonctionnalité ou correction.
5. Conserver les résultats des benchmarks, les conditions des mesures et les écarts connus.
6. Ne pas considérer un algorithme emprunté comme libre de brevet ou de licence sans vérification.
7. Ne pas dupliquer les moteurs DSP entre éditeurs et application de jeu.
8. Ne pas dégrader les caractéristiques physiques pour obtenir un résultat de performance non validé.
9. Préserver la compatibilité des presets ou documenter clairement les migrations.
10. Rapporter les changements, les vérifications effectuées, les limites et les décisions techniques non imposées.

---

**Fin du cahier des charges.**
