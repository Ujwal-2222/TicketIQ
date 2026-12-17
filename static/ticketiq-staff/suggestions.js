(() => {
  const form = byId('create'), title = byId('subject'), description = byId('description');
  const dept = byId('department'), priority = byId('priority');
  const box = element('section', '', 'tools');
  const ask = element('button', 'Suggest department and priority');
  const apply = element('button', 'Apply suggestions', 'primary');
  ask.type = apply.type = 'button';
  const info = element('p', '');
  info.setAttribute('role', 'status');
  box.append(ask, info, apply);
  description.after(box);
  let seq = 0;
  function reset() {
    seq++;
    ask.disabled = false;
    apply.hidden = true;
    apply.onclick = null;
    info.textContent = 'Optional · Include who is affected and how urgent it is.';
  }
  reset();
  form.addEventListener('reset', reset);
  for (const input of [title, description, dept, priority]) input.addEventListener('input', reset);
  ask.onclick = async () => {
    reset();
    if (!title.reportValidity() || !description.reportValidity()) return;
    const id = seq;
    ask.disabled = true;
    info.textContent = 'Checking local models…';
    try {
      const result = await api('/tickets/suggest', {title:title.value, description:description.value});
      if (seq !== id) return;
      const match = Array.from(dept.options).find(o => o.text === result.department && o.value);
      const level = Array.from(priority.options).find(o => o.value.toLowerCase() === result.priority);
      if (!match || !level) throw new Error('No matching option. Select manually or try again.');
      info.textContent = match.text + ' · ' + level.text + ' priority. Check the urgency before applying.';
      apply.hidden = false;
      apply.onclick = () => {
        dept.value = match.value;
        priority.value = level.value;
        apply.hidden = true;
        info.textContent = 'Applied. Review both fields below before submitting.';
      };
    } catch (err) {
      if (seq === id) info.textContent = err.message;
    } finally {
      if (seq === id) ask.disabled = false;
    }
  };
})();
