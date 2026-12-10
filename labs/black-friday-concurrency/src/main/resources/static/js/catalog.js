// Presentation-only metadata; prices are illustrative, not purchase amounts.
export const catalog = [
  {
    "id": "headphone-001",
    "name": "Studio Wireless Headphones",
    "category": "Audio",
    "price": 79,
    "description": "Your everyday escape. A clean over-ear silhouette, soft cushions and a timeless matte black finish.",
    "features": [
      "Over-ear design",
      "Matte black finish",
      "Soft cushioned earcups"
    ],
    "color": "Matte black",
    "image": "/images/headphones.webp"
  },
  {
    "id": "smartwatch-001",
    "name": "Everyday Smartwatch",
    "category": "Wearables",
    "price": 129,
    "description": "A modern wrist essential with a sleek metallic case and comfortable black strap.",
    "features": [
      "Minimalist display",
      "Silver-tone case",
      "Soft black strap"
    ],
    "color": "Silver / black",
    "image": "/images/smartwatch.webp"
  },
  {
    "id": "keyboard-001",
    "name": "Compact Mechanical Keyboard",
    "category": "Workspace",
    "price": 59,
    "description": "Make room for a cleaner desk. A compact layout with sculpted keys and a sophisticated dark finish.",
    "features": [
      "Compact layout",
      "Mechanical key design",
      "Graphite finish"
    ],
    "color": "Graphite",
    "image": "/images/keyboard.webp"
  },
  {
    "id": "mouse-001",
    "name": "Precision Wireless Mouse",
    "category": "Workspace",
    "price": 29,
    "description": "A comfortable sculpted form for your everyday workspace, with a clean wireless design.",
    "features": [
      "Sculpted shape",
      "Wireless design",
      "Textured scroll wheel"
    ],
    "color": "Matte black",
    "image": "/images/mouse.webp"
  }
];
export const productById = id => catalog.find(product => product.id === id);
