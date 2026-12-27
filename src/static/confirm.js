// Ask before doing something that can't be undone, such as removing a user or a mapping.
document.addEventListener("submit", (event) => {
  const question = event.submitter?.dataset.confirm;
  if (question && !confirm(question)) event.preventDefault();
});
