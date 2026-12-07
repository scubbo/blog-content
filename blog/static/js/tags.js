const search = document.querySelector(".tags-search");
const input = document.querySelector("#query");
const tiles = document.querySelectorAll(".tag-tile");
const status = document.querySelector(".empty");

function filterTags() {
  const query = input.value.toLowerCase();
  let matches = 0;
  for (const tile of tiles) {
    const match = tile.dataset.tag.toLowerCase().includes(query);
    tile.hidden = !match;
    if (match) matches++;
  }
  status.textContent = matches ? "" : "No tags match your search. Try another term.";
}

input.addEventListener("input", filterTags);
search.hidden = false;
filterTags();
