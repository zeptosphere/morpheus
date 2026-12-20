'use strict';

/* Scene variants for The Weather House. Pure presentation: each location gets its
   own landscape and house style, while the door and the couple stay at the same
   SVG coordinates so House occupancy and Departure clothing still drive them. */
(function () {
  const DEFS = `
  <defs>
    <linearGradient id="farMtn" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#9ca9b8"/><stop offset="55%" stop-color="#7e8ea2"/><stop offset="100%" stop-color="#596b80"/>
    </linearGradient>
    <linearGradient id="nearMtn" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#74879a"/><stop offset="100%" stop-color="#40536a"/>
    </linearGradient>
    <linearGradient id="snowBank" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#f4f1e8"/><stop offset="100%" stop-color="#cfd6dc"/>
    </linearGradient>
    <linearGradient id="wallWood" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#7c5034"/><stop offset="100%" stop-color="#513021"/>
    </linearGradient>
    <linearGradient id="roofSnow" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#fffdf7"/><stop offset="100%" stop-color="#cdd7e1"/>
    </linearGradient>
    <linearGradient id="windowWarm" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#fff3b5"/><stop offset="55%" stop-color="#f4b64e"/><stop offset="100%" stop-color="#bd6d26"/>
    </linearGradient>
    <linearGradient id="doorWood" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#4a2d1e"/><stop offset="55%" stop-color="#6e472e"/><stop offset="100%" stop-color="#3d2519"/>
    </linearGradient>
    <linearGradient id="water" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#6da5be"/><stop offset="100%" stop-color="#3e738f"/>
    </linearGradient>
    <filter id="softGlow" x="-60%" y="-60%" width="220%" height="220%">
      <feGaussianBlur stdDeviation="8" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <filter id="tinyGlow" x="-80%" y="-80%" width="260%" height="260%">
      <feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
  </defs>`;

  const COUPLE = `
    <g class="figure-wrap"><g class="figure figure-lea">
      <ellipse cx="0" cy="29" rx="13" ry="4" fill="#1d2429" opacity=".25"/>
      <path class="coat" d="M-10 6 C-11 -6 -7 -14 0 -14 C7 -14 11 -6 10 6 L8 22 L-8 22 Z"/>
      <circle class="head" cx="0" cy="-20" r="7"/>
      <path class="hat" d="M-8 -24 C-6 -32 6 -32 8 -24 Z"/>
      <rect class="leg l1" x="-6" y="21" width="4" height="11" rx="2"/>
      <rect class="leg l2" x="2" y="21" width="4" height="11" rx="2"/>
      <g class="umbrella"><path d="M0 14 L0 -34" stroke="#3b3b3b" stroke-width="2"/><path d="M-18 -30 C-14 -46 14 -46 18 -30 Z" fill="#c4513f"/></g>
      <g class="sunglasses"><rect x="-6" y="-22" width="12" height="4" rx="2" fill="#1c1d21"/></g>
    </g></g>
    <g class="figure-wrap" transform="translate(30, 0)"><g class="figure figure-tomas">
      <ellipse cx="0" cy="29" rx="13" ry="4" fill="#1d2429" opacity=".25"/>
      <path class="coat" d="M-11 6 C-12 -6 -8 -14 0 -14 C8 -14 12 -6 11 6 L9 22 L-9 22 Z"/>
      <circle class="head" cx="0" cy="-20" r="7"/>
      <path class="hat" d="M-8 -24 C-6 -32 6 -32 8 -24 Z"/>
      <rect class="leg l1" x="-6" y="21" width="4" height="11" rx="2"/>
      <rect class="leg l2" x="2" y="21" width="4" height="11" rx="2"/>
      <g class="umbrella"><path d="M0 14 L0 -34" stroke="#3b3b3b" stroke-width="2"/><path d="M-18 -30 C-14 -46 14 -46 18 -30 Z" fill="#394d66"/></g>
      <g class="sunglasses"><rect x="-6" y="-22" width="12" height="4" rx="2" fill="#1c1d21"/></g>
    </g></g>
  `;

  const DOOR = `
    <rect x="626" y="354" width="50" height="78" rx="3" fill="#2b1c14"/>
    <rect x="629" y="357" width="44" height="75" fill="#1c130e"/>
    <g id="door-panel">
      <rect x="629" y="357" width="44" height="75" rx="2" fill="url(#doorWood)"/>
      <rect x="636" y="365" width="30" height="24" rx="2" fill="#5b3a25" opacity=".7"/>
      <rect x="636" y="397" width="30" height="26" rx="2" fill="#5b3a25" opacity=".7"/>
      <circle cx="664" cy="396" r="2.6" fill="#d8b06a"/>
    </g>
    <rect x="618" y="431" width="66" height="9" rx="3" fill="#8d7b67"/>
    <g class="lantern" filter="url(#tinyGlow)">
      <line x1="684" y1="330" x2="684" y2="342" stroke="#2b1c14" stroke-width="2"/>
      <rect x="678" y="342" width="12" height="16" rx="3" fill="#f6c869"/>
      <rect x="676" y="341" width="16" height="4" rx="2" fill="#3a2a21"/>
    </g>`;

  const WINDOWS = `
    <g class="windows">
      <rect x="574" y="346" width="42" height="42" rx="4" fill="url(#windowWarm)" filter="url(#softGlow)"/>
      <path d="M595 346 L595 388 M574 367 L616 367" stroke="#433023" stroke-width="3"/>
      <rect x="690" y="346" width="42" height="42" rx="4" fill="url(#windowWarm)" filter="url(#softGlow)"/>
      <path d="M711 346 L711 388 M690 367 L732 367" stroke="#433023" stroke-width="3"/>
    </g>`;

  const PATH = `<path d="M640 414 C606 452 542 494 462 566 C455 573 468 580 480 575 C556 543 625 481 668 423 Z" fill="#e6e1d5" opacity=".5"/>`;

  function pines(x, y, scale, color) {
    return `
      <g transform="translate(${x} ${y}) scale(${scale})">
        <g class="pine-sway">
          <path d="M0 0 L26 -98 L52 0 Z" fill="${color}"/>
          <path d="M8 -42 L26 -118 L44 -42 Z" fill="${color}" opacity=".85"/>
          <path d="M15 -78 L26 -132 L37 -78 Z" fill="${color}" opacity=".8"/>
          <rect x="23" y="-6" width="6" height="22" fill="#3a2b21"/>
        </g>
      </g>`;
  }

  function palm(x, y, scale, lean, color, trunk) {
    return `
      <g transform="translate(${x} ${y}) scale(${scale})">
        <path d="M0 0 C${lean * .3} -26 ${lean * .7} -50 ${lean} -74" stroke="${trunk}" stroke-width="6" fill="none" stroke-linecap="round"/>
        <g transform="translate(${lean} -74)">
          <path d="M0 0 C-28 -12 -50 -4 -62 12 C-38 3 -18 0 0 0 Z" fill="${color}"/>
          <path d="M0 0 C28 -12 50 -4 62 12 C38 3 18 0 0 0 Z" fill="${color}"/>
          <path d="M0 0 C-16 -26 -6 -46 8 -58 C8 -34 8 -16 0 0 Z" fill="${color}" opacity=".9"/>
          <path d="M0 0 C18 -24 28 -40 38 -52 C26 -30 14 -14 0 0 Z" fill="${color}" opacity=".8"/>
          <path d="M0 0 C-6 18 -24 32 -42 38 C-18 26 -8 12 0 0 Z" fill="${color}" opacity=".85"/>
        </g>
      </g>`;
  }

  function cyprès(x, y, scale) {
    return `<g transform="translate(${x} ${y}) scale(${scale})"><path d="M0 0 C-10 -30 -9 -70 0 -108 C9 -70 10 -30 0 0 Z" fill="#2f4a3e"/></g>`;
  }

  // ------------------------------------------------------------ Alpine / Tannay
  function alpineBackdrop(lake) {
    const water = lake ? `
      <path d="M0 392 C220 378 430 384 650 376 C880 368 1030 380 1200 370 L1200 430 L0 430 Z" fill="url(#water)" opacity=".9"/>
      <path d="M80 402 C240 394 360 398 520 392 M700 404 C860 396 980 402 1120 394" stroke="#d7e9ef" stroke-width="2" opacity=".45" fill="none"/>` : '';
    return `
      <path d="M0 315 L105 250 L190 267 L295 176 L382 232 L468 184 L570 255 L668 210 L770 262 L880 188 L980 244 L1085 204 L1200 257 L1200 600 L0 600 Z" fill="url(#farMtn)" opacity=".85"/>
      <path d="M295 176 L330 215 L312 231 L290 216 L270 231 L258 212 Z M468 184 L505 215 L484 234 L460 218 L440 230 L432 213 Z M880 188 L916 219 L894 236 L870 220 L850 232 L842 214 Z" fill="#eef2f5" opacity=".78"/>
      <path d="M0 378 L140 305 L248 334 L360 271 L474 336 L590 295 L715 353 L838 301 L955 349 L1068 310 L1200 365 L1200 600 L0 600 Z" fill="url(#nearMtn)"/>
      <path d="M360 271 L396 305 L374 322 L352 306 L333 318 L326 300 Z" fill="#f3f6f8" opacity=".72"/>
      ${water}
      <path d="M0 428 C160 394 280 406 430 422 C610 441 740 392 910 413 C1040 428 1130 414 1200 404 L1200 600 L0 600 Z" fill="url(#snowBank)"/>
      <path d="M0 505 C190 470 310 492 470 515 C650 541 860 490 1010 512 C1100 525 1160 520 1200 515 L1200 600 L0 600 Z" fill="#f6f4ee" opacity=".7"/>
      ${pines(126, 438, 1, '#243d37')}${pines(78, 458, .82, '#1f3631')}${pines(190, 458, .95, '#274039')}
      ${pines(1018, 452, 1.05, '#223a34')}${pines(1082, 466, .9, '#28433b')}${pines(936, 466, .75, '#203832')}
      ${PATH}
      <g class="fence" stroke="#6b5947" stroke-linecap="round" opacity=".8">
        <path d="M406 488 L690 488 M420 480 L420 502 M460 480 L460 500 M500 480 L500 498 M540 480 L540 496" fill="none" stroke-width="4"/>
        <path d="M430 476 L430 504 M450 476 L450 504 M470 476 L470 504 M490 476 L490 504 M510 476 L510 504 M530 476 L530 504" fill="none" stroke-width="2" opacity=".5"/>
      </g>`;
  }

  function alpineHouse(snow) {
    const roof = snow ? `
      <path d="M512 316 C560 270 602 238 650 214 C698 238 744 272 806 316 C764 300 720 286 650 286 C592 286 550 300 512 316 Z" fill="url(#roofSnow)"/>
      <path d="M532 309 C574 272 610 250 650 230 C690 250 728 276 776 309 C740 298 700 294 650 294 C602 294 566 299 532 309 Z" fill="#fff" opacity=".6"/>` : `
      <path d="M512 316 L650 214 L806 316 Z" fill="#6f5140"/>
      <path d="M532 312 L650 230 L782 312 Z" fill="#8a6653"/>`;
    return `
      <g class="chalet">
        <rect x="712" y="254" width="26" height="58" fill="#6d5647"/>
        <rect x="706" y="250" width="38" height="10" rx="3" fill="${snow ? '#e8edf1' : '#b7a795'}"/>
        <g class="smoke" aria-hidden="true"><circle cx="726" cy="242" r="7"/><circle cx="733" cy="228" r="9"/><circle cx="722" cy="214" r="6"/><circle cx="738" cy="203" r="8"/></g>
        <path d="M556 312 L746 312 L746 432 L556 432 Z" fill="url(#wallWood)"/>
        <path d="M556 312 L746 312 L754 432 L548 432 Z" fill="#3e2a1d" opacity=".25"/>
        <g stroke="#3d281b" stroke-width="3" opacity=".55"><path d="M556 354 L746 354 M556 396 L746 396 M604 312 L604 432 M652 312 L652 432 M700 312 L700 432"/></g>
        <path d="M520 316 L650 226 L798 316 Z" fill="#3a2a21"/>${roof}
        <path d="M514 316 L806 316 L798 328 L522 328 Z" fill="#2d1f17"/>
        ${WINDOWS}${DOOR}
      </g>`;
  }

  // ------------------------------------------------------------ Namur
  function namurBackdrop() {
    return `
      <path d="M0 330 L160 282 L320 310 L520 246 L720 304 L900 268 L1080 300 L1200 282 L1200 600 L0 600 Z" fill="#8596a1" opacity=".75"/>
      <path d="M0 382 L180 350 L420 366 L650 338 L900 370 L1200 344 L1200 480 L0 480 Z" fill="#6f897f"/>
      <path d="M430 340 L520 282 L610 302 L640 340 Z" fill="#8b877a"/>
      <g fill="#716f64"><rect x="500" y="288" width="34" height="38"/><rect x="540" y="280" width="44" height="46"/><rect x="590" y="296" width="28" height="30"/><path d="M496 288 L516 270 L540 288 Z M536 280 L562 256 L590 280 Z"/></g>
      <path d="M0 402 C260 380 420 392 650 382 C880 372 1040 388 1200 378 L1200 452 L0 452 Z" fill="url(#water)" opacity=".92"/>
      <path d="M80 414 C240 406 380 410 540 404 M700 416 C860 408 980 412 1120 406" stroke="#d3e6ed" stroke-width="2" opacity=".45" fill="none"/>
      <path d="M0 446 C240 426 430 442 650 436 C870 430 1030 448 1200 436 L1200 600 L0 600 Z" fill="#7d9a76"/>
      <path d="M0 520 C230 490 420 512 650 520 C860 528 1030 496 1200 508 L1200 600 L0 600 Z" fill="#8ba983" opacity=".8"/>
      ${pines(120, 470, .9, '#335140')}${pines(190, 478, .75, '#3e5f49')}${pines(1030, 466, 1, '#335140')}${pines(1100, 490, .8, '#40634c')}
      ${PATH}
      <g stroke="#6b5a45" stroke-linecap="round"><path d="M350 500 L690 500 M360 490 L360 516 M400 490 L400 512 M440 490 L440 512 M480 490 L480 510" fill="none" stroke-width="4"/></g>`;
  }

  function namurHouse() {
    return `
      <g class="chalet">
        <rect x="700" y="252" width="26" height="60" fill="#6c5b4d"/><rect x="694" y="248" width="38" height="10" rx="3" fill="#4a4038"/>
        <g class="smoke" aria-hidden="true"><circle cx="714" cy="240" r="7"/><circle cx="720" cy="226" r="8"/><circle cx="712" cy="212" r="6"/></g>
        <path d="M556 312 L746 312 L746 432 L556 432 Z" fill="#8b6655"/>
        <path d="M556 312 L746 312 L746 432 L556 432 Z" fill="none" stroke="#5d4438" stroke-width="2"/>
        <g stroke="#684c3e" stroke-width="1.5" opacity=".5"><path d="M556 340 L746 340 M556 368 L746 368 M556 396 L746 396 M586 312 L586 432 M616 312 L616 432 M676 312 L676 432 M706 312 L706 432 M736 312 L736 432"/></g>
        <path d="M520 312 L650 228 L798 312 Z" fill="#3d4856"/><path d="M540 308 L650 240 L778 308 Z" fill="#4b596a"/>
        <path d="M514 312 L806 312 L798 324 L522 324 Z" fill="#2c343f"/>
        ${WINDOWS}${DOOR}
        <path d="M622 354 L622 432 M680 354 L680 432" stroke="#4d5e4a" stroke-width="6" opacity=".85"/>
      </g>`;
  }

  // ------------------------------------------------------------ London
  function londonBackdrop() {
    return `
      <g opacity=".38" fill="#53647a">
        <rect x="100" y="286" width="34" height="150"/><path d="M100 286 L117 256 L134 286 Z"/>
        <circle cx="1010" cy="332" r="62" fill="none" stroke="#53647a" stroke-width="5"/><circle cx="1010" cy="332" r="48" fill="none" stroke="#53647a" stroke-width="2"/>
        <path d="M640 250 L668 436 L612 436 Z"/><rect x="860" y="300" width="42" height="136"/>
      </g>
      <path d="M0 392 L330 380 L700 390 L1200 372 L1200 600 L0 600 Z" fill="#a39a90"/>
      <g fill="#7c5c53">
        <rect x="40" y="330" width="130" height="110"/><path d="M32 330 L105 292 L178 330 Z" fill="#585d66"/>
        <rect x="190" y="316" width="118" height="124"/><path d="M184 316 L249 282 L314 316 Z" fill="#626973"/>
        <rect x="780" y="322" width="140" height="118"/><path d="M772 322 L850 286 L928 322 Z" fill="#5b616a"/>
        <rect x="940" y="336" width="120" height="104"/><path d="M934 336 L1000 302 L1066 336 Z" fill="#666d76"/>
        <rect x="1080" y="326" width="120" height="114"/><path d="M1074 326 L1140 294 L1206 326 Z" fill="#5b616a"/>
      </g>
      <g fill="#e8d4a8" opacity=".8">
        <rect x="60" y="352" width="14" height="24"/><rect x="96" y="352" width="14" height="24"/><rect x="132" y="352" width="14" height="24"/>
        <rect x="206" y="342" width="14" height="26"/><rect x="242" y="342" width="14" height="26"/><rect x="278" y="342" width="14" height="26"/>
        <rect x="806" y="348" width="16" height="26"/><rect x="846" y="348" width="16" height="26"/><rect x="886" y="348" width="16" height="26"/>
      </g>
      ${pines(480, 456, .7, '#4c5f4e')}${pines(760, 450, .65, '#4f6452')}
      <g stroke="#4d4640" stroke-linecap="round" fill="none">
        <path d="M240 500 L960 500" stroke-width="5" opacity=".55"/><path d="M258 470 L258 516 M330 470 L330 510" stroke-width="3" opacity=".5"/>
      </g>
      <g><rect x="876" y="330" width="7" height="170" fill="#3b3d42"/><circle cx="879" cy="322" r="12" fill="#f4cf85" filter="url(#tinyGlow)"/><rect x="864" y="328" width="30" height="6" rx="3" fill="#3b3d42"/></g>
      ${PATH}
      <path d="M0 560 C220 536 390 564 600 572 C800 580 1000 546 1200 556 L1200 600 L0 600 Z" fill="#8f8880"/>
      <g stroke="#6c655e" stroke-width="2" opacity=".5"><path d="M0 580 L1200 580 M0 592 L1200 592"/></g>`;
  }

  function londonHouse() {
    return `
      <g class="chalet">
        <rect x="680" y="268" width="22" height="64" fill="#6b4f44"/><rect x="674" y="264" width="34" height="9" rx="3" fill="#403a37"/>
        <g class="smoke" aria-hidden="true"><circle cx="691" cy="256" r="6"/><circle cx="697" cy="242" r="8"/><circle cx="689" cy="228" r="5"/></g>
        <rect x="556" y="332" width="190" height="100" fill="#855f55"/>
        <rect x="548" y="316" width="206" height="18" rx="3" fill="#4b4f56"/>
        <path d="M548 316 L650 250 L752 316 Z" fill="#4b4f56"/>
        <g stroke="#65463e" stroke-width="1.2" opacity=".55"><path d="M556 348 L746 348 M556 372 L746 372 M556 396 L746 396 M580 332 L580 432 M604 332 L604 432 M652 332 L652 432 M700 332 L700 432 M724 332 L724 432"/></g>
        <g class="windows">
          <rect x="570" y="342" width="40" height="50" rx="2" fill="#fff4cd" filter="url(#softGlow)"/>
          <path d="M590 342 L590 392 M570 367 L610 367" stroke="#3d3a38" stroke-width="3"/>
          <rect x="694" y="342" width="40" height="50" rx="2" fill="#fff4cd" filter="url(#softGlow)"/>
          <path d="M714 342 L714 392 M694 367 L734 367" stroke="#3d3a38" stroke-width="3"/>
        </g>
        <rect x="626" y="354" width="50" height="78" rx="2" fill="#e8dfd0"/>
        <rect x="629" y="357" width="44" height="75" fill="#1f2620"/>
        <g id="door-panel"><rect x="629" y="357" width="44" height="75" rx="2" fill="#2f473b"/><rect x="636" y="366" width="30" height="22" fill="#3d5a4b"/><rect x="636" y="397" width="30" height="26" fill="#3d5a4b"/><circle cx="664" cy="396" r="2.6" fill="#d8b06a"/></g>
        <rect x="618" y="431" width="66" height="9" rx="2" fill="#a3988b"/>
        <g class="lantern" filter="url(#tinyGlow)"><line x1="682" y1="326" x2="682" y2="340" stroke="#2b2622" stroke-width="2"/><rect x="676" y="340" width="12" height="16" rx="3" fill="#f6c869"/><rect x="674" y="339" width="16" height="4" rx="2" fill="#2b2622"/></g>
      </g>`;
  }

  // ------------------------------------------------------------ Amsterdam
  function amsterdamBackdrop() {
    return `
      <g opacity=".9">
        <path d="M20 398 L20 230 L70 230 L70 208 L90 208 L90 230 L110 230 L110 398 Z" fill="#7a4e45"/>
        <path d="M140 398 L140 210 L180 210 L180 182 L205 182 L205 210 L236 210 L236 398 Z" fill="#6f4f4c"/>
        <path d="M266 398 L266 244 L300 244 L300 214 L324 214 L324 244 L356 244 L356 398 Z" fill="#7f5b4a"/>
        <path d="M392 398 L392 260 L428 260 L428 398 Z" fill="#6b4b44"/>
        <path d="M460 398 L460 236 L500 236 L500 202 L516 202 L516 236 L548 236 L548 398 Z" fill="#7b564a"/>
        <path d="M800 398 L800 246 L834 246 L834 214 L858 214 L858 246 L888 246 L888 398 Z" fill="#765449"/>
        <path d="M930 398 L930 224 L970 224 L970 194 L990 194 L990 224 L1024 224 L1024 398 Z" fill="#80594c"/>
        <path d="M1060 398 L1060 252 L1100 252 L1100 398 Z" fill="#6d4d45"/>
        <g fill="#f0d9a7" opacity=".8">
          <rect x="36" y="252" width="20" height="30"/><rect x="36" y="300" width="20" height="30"/>
          <rect x="158" y="238" width="22" height="32"/><rect x="196" y="238" width="22" height="32"/><rect x="158" y="292" width="22" height="32"/>
          <rect x="282" y="270" width="20" height="30"/><rect x="320" y="270" width="20" height="30"/>
          <rect x="474" y="262" width="20" height="30"/><rect x="510" y="262" width="20" height="30"/>
          <rect x="814" y="270" width="20" height="30"/><rect x="850" y="270" width="20" height="30"/>
          <rect x="948" y="254" width="22" height="32"/><rect x="986" y="254" width="22" height="32"/>
        </g>
      </g>
      <path d="M0 398 C260 386 500 394 760 384 C960 376 1080 388 1200 382 L1200 470 L0 470 Z" fill="url(#water)" opacity=".95"/>
      <path d="M0 420 C200 412 360 416 540 410 M660 424 C840 416 990 420 1160 412" stroke="#d6e8ef" stroke-width="2" opacity=".45" fill="none"/>
      <g fill="none" stroke="#5b4636" stroke-width="10"><path d="M180 460 C250 390 350 390 420 460"/></g>
      <g fill="none" stroke="#6d5440" stroke-width="4"><path d="M192 456 C252 402 348 402 408 456"/></g>
      <path d="M0 470 C240 452 430 462 650 458 C870 454 1030 470 1200 458 L1200 600 L0 600 Z" fill="#6e7c6f"/>
      <path d="M0 520 C230 500 430 514 650 518 C860 522 1030 498 1200 508 L1200 600 L0 600 Z" fill="#617264"/>
      ${palm(140, 486, .85, 12, '#42624a', '#5a4634')}${palm(1080, 486, .9, -10, '#42624a', '#5a4634')}
      ${PATH}
      <g stroke="#4d443b" stroke-width="4" stroke-linecap="round" fill="none"><path d="M360 498 L680 498 M372 486 L372 512 M420 486 L420 508 M468 486 L468 508 M516 486 L516 506"/></g>
      <g fill="none" stroke="#3e3a36" stroke-width="3"><circle cx="850" cy="490" r="14"/><circle cx="898" cy="490" r="14"/><path d="M850 490 L874 468 L898 490 M874 468 L886 490"/></g>`;
  }

  function amsterdamHouse() {
    return `
      <g class="chalet">
        <path d="M556 342 L746 342 L746 432 L556 432 Z" fill="#7d4a3e"/>
        <path d="M550 342 L650 252 L798 342 Z" fill="#3f3c3b"/>
        <path d="M574 342 L650 272 L774 342 Z" fill="#4b4644"/>
        <path d="M620 342 L620 278 L650 250 L680 278 L680 342 Z" fill="#845044"/>
        <path d="M646 256 L654 256 L654 320 L646 320 Z" fill="#3a302c"/>
        <rect x="678" y="240" width="7" height="42" fill="#3c322d"/><circle cx="681" cy="238" r="5" fill="none" stroke="#3c322d" stroke-width="3"/>
        <g class="windows">
          <rect x="572" y="354" width="38" height="34" rx="2" fill="url(#windowWarm)" filter="url(#softGlow)"/>
          <path d="M591 354 L591 388 M572 371 L610 371" stroke="#3a2c24" stroke-width="3"/>
          <rect x="692" y="354" width="38" height="34" rx="2" fill="url(#windowWarm)" filter="url(#softGlow)"/>
          <path d="M711 354 L711 388 M692 371 L730 371" stroke="#3a2c24" stroke-width="3"/>
        </g>
        <rect x="626" y="354" width="50" height="78" rx="3" fill="#2c2420"/>
        <rect x="629" y="357" width="44" height="75" fill="#1c1613"/>
        <g id="door-panel"><rect x="629" y="357" width="44" height="75" rx="2" fill="#243c3d"/><rect x="636" y="365" width="30" height="24" fill="#2f4f50"/><rect x="636" y="397" width="30" height="26" fill="#2f4f50"/><circle cx="664" cy="396" r="2.6" fill="#d8b06a"/></g>
        <rect x="618" y="431" width="66" height="9" rx="2" fill="#8f8a7f"/>
        <g class="lantern" filter="url(#tinyGlow)"><line x1="684" y1="330" x2="684" y2="342" stroke="#241e1b" stroke-width="2"/><rect x="678" y="342" width="12" height="16" rx="3" fill="#f6c869"/><rect x="676" y="341" width="16" height="4" rx="2" fill="#241e1b"/></g>
      </g>`;
  }

  // ------------------------------------------------------------ Riviera / Mediterranean
  function coastBackdrop(kind) {
    const warm = kind === 'ferrat';
    const sea = warm ? '#4f8fae' : '#5d9db3';
    const land = warm ? '#8a9a78' : '#b3a37e';
    const beach = kind === 'pollensa' ? `
      <path d="M0 452 C240 432 430 444 650 438 C870 432 1030 448 1200 438 L1200 520 L0 520 Z" fill="#e5d2ac"/>` : '';
    return `
      <path d="M0 300 L150 246 L280 270 L430 214 L560 262 L700 228 L850 272 L1000 238 L1110 268 L1200 252 L1200 400 L0 400 Z" fill="${warm ? '#7f95a6' : '#98a7ae'}" opacity=".55"/>
      <path d="M0 346 C250 336 480 342 720 334 C920 328 1060 340 1200 334 L1200 600 L0 600 Z" fill="${sea}" opacity=".92"/>
      <path d="M40 372 C220 362 360 368 520 362 M660 376 C830 368 980 372 1140 364" stroke="#d7edf0" stroke-width="2" opacity=".5" fill="none"/>
      <path d="M0 408 C220 384 420 398 650 390 C860 382 1040 400 1200 388 L1200 600 L0 600 Z" fill="${land}"/>
      ${beach}
      <path d="M0 512 C230 484 430 508 650 514 C860 520 1030 490 1200 502 L1200 600 L0 600 Z" fill="${warm ? '#7c8c69' : '#c7b58d'}" opacity=".9"/>
      ${cyprès(110, 488, .8)}${cyprès(190, 500, .65)}
      ${palm(1010, 492, 1.0, -14, warm ? '#3f6a4c' : '#426241', '#6b553b')}
      ${palm(1080, 504, .8, -8, warm ? '#3f6a4c' : '#4a6b47', '#6b553b')}
      ${kind === 'pollensa' ? pines(120, 470, .8, '#35553f') + pines(180, 480, .65, '#44684c') : ''}
      ${PATH}
      <g stroke="#8c7b62" stroke-linecap="round" fill="none"><path d="M350 502 L690 502" stroke-width="4"/><path d="M364 488 L364 516 M410 488 L410 510 M456 488 L456 510 M502 488 L502 508" stroke-width="3"/></g>`;
  }

  function capFerratHouse() {
    return `
      <g class="chalet">
        <path d="M556 332 L746 332 L746 432 L556 432 Z" fill="#e4b37d"/>
        <path d="M556 332 L746 332 L746 432 L556 432 Z" fill="none" stroke="#c5905f" stroke-width="2"/>
        <path d="M530 332 L650 258 L804 332 Z" fill="#b65a40"/>
        <path d="M548 332 L650 270 L782 332 Z" fill="#c76a4b"/>
        <path d="M512 332 L806 332 L796 344 L522 344 Z" fill="#8d4634"/>
        <g fill="#4e7f85"><rect x="560" y="344" width="14" height="52" rx="2"/><rect x="618" y="344" width="14" height="52" rx="2"/><rect x="682" y="344" width="14" height="52" rx="2"/><rect x="738" y="344" width="14" height="52" rx="2"/></g>
        ${WINDOWS}${DOOR}
        <path d="M560 344 C580 328 600 330 614 340 C628 326 650 330 664 342 C682 332 706 336 718 344" stroke="#4c7a4f" stroke-width="5" fill="none" opacity=".85"/>
        <g fill="#c74f74"><circle cx="576" cy="334" r="4"/><circle cx="596" cy="338" r="3"/><circle cx="606" cy="330" r="4"/><circle cx="640" cy="330" r="3"/><circle cx="656" cy="337" r="4"/><circle cx="700" cy="334" r="3"/></g>
        <g class="lantern" filter="url(#tinyGlow)"><line x1="684" y1="330" x2="684" y2="342" stroke="#5a3a2a" stroke-width="2"/><rect x="678" y="342" width="12" height="16" rx="3" fill="#f6c869"/><rect x="676" y="341" width="16" height="4" rx="2" fill="#5a3a2a"/></g>
      </g>`;
  }

  function pollensaHouse() {
    return `
      <g class="chalet">
        <path d="M556 336 L746 336 L746 432 L556 432 Z" fill="#f1e7d4"/>
        <path d="M556 336 L746 336 L746 432 L556 432 Z" fill="none" stroke="#d4c3a4" stroke-width="2"/>
        <path d="M532 336 L650 264 L802 336 Z" fill="#c16a47"/>
        <path d="M550 336 L650 276 L782 336 Z" fill="#cf7754"/>
        <path d="M512 336 L806 336 L796 348 L522 348 Z" fill="#99533a"/>
        <g fill="#557d61"><rect x="560" y="350" width="14" height="48" rx="2"/><rect x="618" y="350" width="14" height="48" rx="2"/><rect x="682" y="350" width="14" height="48" rx="2"/><rect x="738" y="350" width="14" height="48" rx="2"/></g>
        ${WINDOWS}${DOOR}
        <g class="lantern" filter="url(#tinyGlow)"><line x1="684" y1="330" x2="684" y2="342" stroke="#5a3a2a" stroke-width="2"/><rect x="678" y="342" width="12" height="16" rx="3" fill="#f6c869"/><rect x="676" y="341" width="16" height="4" rx="2" fill="#5a3a2a"/></g>
      </g>`;
  }

  // ------------------------------------------------------------ Sevilla
  function sevillaBackdrop() {
    return `
      <g opacity=".45" fill="#a08b76">
        <path d="M900 250 L930 250 L930 396 L900 396 Z"/><path d="M880 250 L950 250 L915 216 Z"/>
        <rect x="890" y="326" width="50" height="14"/><rect x="906" y="248" width="18" height="30" rx="9"/>
      </g>
      <path d="M0 366 C260 352 460 360 700 352 C900 346 1060 362 1200 352 L1200 600 L0 600 Z" fill="#c7a27d"/>
      <path d="M0 386 L220 372 L260 398 L30 410 Z M760 376 L1000 356 L1200 380 L1200 420 L800 412 Z" fill="#ae7a58"/>
      <g fill="#b55c41"><path d="M250 398 L330 366 L410 398 Z"/><path d="M1000 392 L1080 364 L1160 392 Z"/></g>
      <path d="M0 440 C240 420 440 436 650 430 C860 424 1040 444 1200 432 L1200 600 L0 600 Z" fill="#d8bea0"/>
      <path d="M0 512 C230 490 430 506 650 514 C860 522 1030 494 1200 504 L1200 600 L0 600 Z" fill="#c9a783"/>
      <g stroke="#b28d6a" stroke-width="2" opacity=".6"><path d="M0 470 L1200 470 M0 486 L1200 486 M0 532 L1200 532"/></g>
      <g transform="translate(1240 0) scale(-1 1)">${palm(240, 486, .9, 12, '#42613d', '#6b5338')}</g>
      ${palm(1010, 492, 1.0, -12, '#42613d', '#6b5338')}
      <g transform="translate(120 480)"><rect x="0" y="0" width="7" height="42" fill="#5e4630"/><circle cx="-10" cy="-8" r="18" fill="#4c6b3b"/><circle cx="10" cy="-10" r="20" fill="#567744"/><circle cx="2" cy="-26" r="15" fill="#4c6b3b"/><g fill="#e8963a"><circle cx="-12" cy="-4" r="4"/><circle cx="8" cy="-16" r="4"/><circle cx="16" cy="-2" r="3.5"/><circle cx="-2" cy="-24" r="3.5"/></g></g>
      ${PATH}
      <g stroke="#9b8063" stroke-linecap="round" fill="none"><path d="M360 506 L690 506" stroke-width="4"/><path d="M372 492 L372 520 M420 492 L420 514 M468 492 L468 514 M516 492 L516 512" stroke-width="3"/></g>`;
  }

  function sevillaHouse() {
    return `
      <g class="chalet">
        <path d="M556 328 L746 328 L746 432 L556 432 Z" fill="#ead2a4"/>
        <path d="M556 328 L746 328 L746 432 L556 432 Z" fill="none" stroke="#caab7a" stroke-width="2"/>
        <path d="M530 328 L650 256 L804 328 Z" fill="#b65a3d"/>
        <path d="M548 328 L650 270 L782 328 Z" fill="#c76a48"/>
        <path d="M512 328 L806 328 L796 340 L522 340 Z" fill="#8d4634"/>
        ${WINDOWS}${DOOR}
        <g stroke="#6e5438" stroke-width="2" opacity=".8"><rect x="566" y="340" width="56" height="6"/><rect x="680" y="340" width="56" height="6"/><path d="M568 346 L568 392 M620 346 L620 392 M682 346 L682 392 M734 346 L734 392"/></g>
        <g class="lantern" filter="url(#tinyGlow)"><line x1="684" y1="330" x2="684" y2="342" stroke="#5a3a2a" stroke-width="2"/><rect x="678" y="342" width="12" height="16" rx="3" fill="#f6c869"/><rect x="676" y="341" width="16" height="4" rx="2" fill="#5a3a2a"/></g>
      </g>`;
  }

  // ------------------------------------------------------------ Bangkok
  function bangkokBackdrop() {
    return `
      <g opacity=".42" fill="#5d6d6a">
        <path d="M860 398 L860 300 L884 282 L908 300 L908 398 Z"/><path d="M874 282 L884 238 L894 282 Z"/>
        <path d="M930 398 L930 320 L952 300 L974 320 L974 398 Z"/><path d="M942 300 L952 260 L962 300 Z"/>
        <path d="M800 398 L800 344 L824 330 L848 344 L848 398 Z"/>
      </g>
      <path d="M0 392 C260 380 480 388 720 380 C920 374 1060 388 1200 378 L1200 600 L0 600 Z" fill="#6f8f62" opacity=".85"/>
      <path d="M0 418 C240 408 430 414 650 408 C860 402 1030 418 1200 408 L1200 476 L0 476 Z" fill="#7a8a6a" opacity=".9"/>
      <path d="M0 430 C250 416 450 426 660 420 C880 414 1050 430 1200 420 L1200 475 L0 475 Z" fill="url(#water)" opacity=".85"/>
      <path d="M0 482 C240 464 440 476 650 470 C870 464 1030 484 1200 472 L1200 600 L0 600 Z" fill="#4f6f45"/>
      <path d="M0 545 C230 520 430 536 650 540 C860 544 1030 516 1200 526 L1200 600 L0 600 Z" fill="#405f3a"/>
      ${palm(120, 486, 1.05, 16, '#356340', '#5a4a32')}
      ${palm(210, 502, .8, 10, '#3e6d46', '#5a4a32')}
      ${palm(1040, 492, 1.1, -16, '#356340', '#5a4a32')}
      ${palm(1120, 504, .85, -8, '#3e6d46', '#5a4a32')}
      <g fill="#3c5c3a"><ellipse cx="300" cy="512" rx="34" ry="16"/><ellipse cx="346" cy="500" rx="26" ry="14"/><ellipse cx="880" cy="512" rx="32" ry="15"/></g>
      ${PATH}
      <g stroke="#6d5a3f" stroke-width="4" stroke-linecap="round"><path d="M360 504 L690 504 M372 490 L372 520 M420 490 L420 512 M468 490 L468 512 M516 490 L516 510"/></g>`;
  }

  function bangkokHouse() {
    return `
      <g class="chalet">
        <path d="M552 432 L552 352 L590 352 L590 432 Z M712 432 L712 352 L750 352 L750 432 Z" fill="#4a3525"/>
        <path d="M540 352 L760 352 L760 432 L540 432 Z" fill="#6d4a33"/>
        <path d="M540 352 L760 352 L760 432 L540 432 Z" fill="none" stroke="#4c3324" stroke-width="2"/>
        <g stroke="#4a3223" stroke-width="2" opacity=".7"><path d="M560 352 L560 432 M600 352 L600 432 M640 352 L640 432 M680 352 L680 432 M720 352 L720 432 M540 380 L760 380 M540 410 L760 410"/></g>
        <path d="M506 356 L650 248 L814 356 Z" fill="#3d2b23"/>
        <path d="M530 356 L650 266 L790 356 Z" fill="#4d372b"/>
        <path d="M520 356 L650 272 L650 248 L532 356 Z" fill="#33241e" opacity=".5"/>
        <g class="windows">
          <rect x="570" y="356" width="38" height="34" rx="2" fill="url(#windowWarm)" filter="url(#softGlow)"/>
          <path d="M589 356 L589 390 M570 373 L608 373" stroke="#3b291e" stroke-width="3"/>
          <rect x="692" y="356" width="38" height="34" rx="2" fill="url(#windowWarm)" filter="url(#softGlow)"/>
          <path d="M711 356 L711 390 M692 373 L730 373" stroke="#3b291e" stroke-width="3"/>
        </g>
        <rect x="626" y="354" width="50" height="78" rx="3" fill="#2e2018"/>
        <rect x="629" y="357" width="44" height="75" fill="#1b120d"/>
        <g id="door-panel"><rect x="629" y="357" width="44" height="75" rx="2" fill="#5a3824"/><rect x="636" y="365" width="30" height="24" fill="#6d472e"/><rect x="636" y="397" width="30" height="26" fill="#6d472e"/><circle cx="664" cy="396" r="2.6" fill="#d8b06a"/></g>
        <rect x="618" y="431" width="66" height="9" rx="2" fill="#7d6a50"/>
        <g class="lantern" filter="url(#tinyGlow)"><line x1="684" y1="330" x2="684" y2="342" stroke="#2b1c14" stroke-width="2"/><rect x="678" y="342" width="12" height="16" rx="3" fill="#f6c869"/><rect x="676" y="341" width="16" height="4" rx="2" fill="#2b1c14"/></g>
      </g>`;
  }

  // ------------------------------------------------------------ place table
  const SCENES = {
    divonne: {
      caption: 'Alpine meadow above Divonne-les-Bains', houseName: 'The little chalet', indoor: 'indoors by the fire',
      sky: { dawn: ['#6682a4', '#d9ac9e', '#f5ddb7'], day: ['#7fa8c8', '#c9dce4', '#f2dfbf'], dusk: ['#3c4c72', '#b87467', '#f0c08d'], night: ['#08122a', '#182744', '#35425e'] },
      backdrop: () => alpineBackdrop(false), house: () => alpineHouse(true),
      front: `<path d="M0 568 C220 540 390 566 600 574 C800 582 1000 548 1200 558 L1200 600 L0 600 Z" fill="#fbfaf5"/>`,
    },
    tannay: {
      caption: 'Lakeside at Tannay, looking across Lake Geneva', houseName: 'The little chalet', indoor: 'indoors by the fire',
      sky: { dawn: ['#6884a6', '#dcb0a3', '#f5e0bc'], day: ['#7fa8c8', '#c9dce4', '#f2dfbf'], dusk: ['#3c4c72', '#b87467', '#f0c08d'], night: ['#08122a', '#182744', '#35425e'] },
      backdrop: () => alpineBackdrop(true), house: () => alpineHouse(true),
      front: `<path d="M0 568 C220 540 390 566 600 574 C800 582 1000 548 1200 558 L1200 600 L0 600 Z" fill="#fbfaf5"/>`,
    },
    namur: {
      caption: 'A brick house above the Meuse at Namur', houseName: 'The little house', indoor: 'indoors by the fire',
      sky: { dawn: ['#78879c', '#cbb6a8', '#e8d5b8'], day: ['#8ea3b5', '#c4d0d4', '#e5dcc8'], dusk: ['#414d6a', '#a77670', '#e2b78e'], night: ['#0b1527', '#1b2a3d', '#344254'] },
      backdrop: () => namurBackdrop(), house: () => namurHouse(),
      front: `<path d="M0 566 C220 540 390 560 600 568 C800 576 1000 546 1200 556 L1200 600 L0 600 Z" fill="#72906c"/>`,
    },
    london: {
      caption: 'A vantage over a London terrace', houseName: 'The little town house', indoor: 'indoors by the fire',
      sky: { dawn: ['#7f8da0', '#cdbfb4', '#e9d9c1'], day: ['#92a4b4', '#c4cfd6', '#e3dcd0'], dusk: ['#424a63', '#9f7372', '#d8ae90'], night: ['#0b1220', '#1a2537', '#303a4b'] },
      backdrop: () => londonBackdrop(), house: () => londonHouse(),
      front: `<path d="M0 566 C220 546 390 564 600 572 C800 580 1000 552 1200 560 L1200 600 L0 600 Z" fill="#88817a"/>`,
    },
    amsterdam: {
      caption: 'A gabled house beside an Amsterdam canal', houseName: 'The little canal house', indoor: 'indoors by the fire',
      sky: { dawn: ['#7a8aa0', '#cfbfb2', '#ead5b9'], day: ['#8ca6bb', '#c6d4d8', '#e7dcc8'], dusk: ['#414b66', '#a3746c', '#dcb08c'], night: ['#0a1424', '#1a283d', '#334154'] },
      backdrop: () => amsterdamBackdrop(), house: () => amsterdamHouse(),
      front: `<path d="M0 566 C220 544 390 560 600 566 C800 572 1000 550 1200 558 L1200 600 L0 600 Z" fill="#5b6b5d"/>`,
    },
    'saint-jean-cap-ferrat': {
      caption: 'A villa above the bay at Saint-Jean-Cap-Ferrat', houseName: 'The little villa', indoor: 'indoors in the shade',
      sky: { dawn: ['#7e93ad', '#e0b6a5', '#f5ddba'], day: ['#69a6c8', '#a9cfe0', '#f0dcb9'], dusk: ['#525176', '#c77b70', '#eeb986'], night: ['#0c1b34', '#1d334f', '#3c4a63'] },
      backdrop: () => coastBackdrop('ferrat'), house: () => capFerratHouse(),
      front: `<path d="M0 566 C220 542 390 558 600 566 C800 574 1000 546 1200 556 L1200 600 L0 600 Z" fill="#73825f"/>`,
    },
    'puerto-pollensa': {
      caption: 'A whitewashed house above the bay at Puerto Pollensa', houseName: 'The little villa', indoor: 'indoors in the shade',
      sky: { dawn: ['#8196ae', '#e5bba7', '#f5dfbd'], day: ['#6ca8c6', '#b4d3dd', '#f0d9b0'], dusk: ['#545277', '#c47d6d', '#eab582'], night: ['#0c1b33', '#1d314d', '#3c4960'] },
      backdrop: () => coastBackdrop('pollensa'), house: () => pollensaHouse(),
      front: `<path d="M0 566 C220 544 390 560 600 568 C800 576 1000 548 1200 558 L1200 600 L0 600 Z" fill="#dbc8a2"/>`,
    },
    sevilla: {
      caption: 'A courtyard house in the Seville evening', houseName: 'The little casa', indoor: 'indoors in the shade',
      sky: { dawn: ['#8b93ac', '#e5b7a0', '#f5ddb6'], day: ['#74a8c4', '#c0d5d6', '#f2dcb6'], dusk: ['#5d4d76', '#cb7d66', '#eeb37f'], night: ['#101a30', '#23304a', '#3e4a5f'] },
      backdrop: () => sevillaBackdrop(), house: () => sevillaHouse(),
      front: `<path d="M0 566 C220 544 390 560 600 568 C800 576 1000 548 1200 558 L1200 600 L0 600 Z" fill="#bf9c76"/>`,
    },
    bangkok: {
      caption: 'A teak house by the river in Bangkok', houseName: 'The little house', indoor: 'indoors away from the heat',
      sky: { dawn: ['#7b93a3', '#ddc0a7', '#f0dcb2'], day: ['#77b0c7', '#cddfd5', '#f2ddb3'], dusk: ['#4d426c', '#c97b69', '#edb279'], night: ['#0c1927', '#1f2d3d', '#3d4a55'] },
      backdrop: () => bangkokBackdrop(), house: () => bangkokHouse(),
      front: `<path d="M0 566 C220 542 390 560 600 568 C800 576 1000 548 1200 558 L1200 600 L0 600 Z" fill="#3d5b37"/>`,
    },
  };

  function build(key) {
    const scene = SCENES[key] || SCENES.divonne;
    return `<defs>${DEFS.replace(/^[\s\S]*?<defs>|<\/defs>[\s\S]*$/g, '').trim()}</defs>` + scene.backdrop() +
      scene.house() +
      `<g transform="translate(638 402)"><g id="couple" class="couple" aria-label="The couple">${COUPLE}</g></g>` +
      scene.front;
  }

  window.WEATHER_HOUSE_SCENES = { build, scenes: SCENES };
})();
